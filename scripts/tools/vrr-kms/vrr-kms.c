// SPDX-License-Identifier: MIT
/*
 * vrr-kms: drive a KMS display with a variable refresh rate and measure what
 * comes out.
 *
 *   vrr-kms [-d /dev/dri/cardN] [-r HZ] [-n] [-g CHIP:LINE] [PHASE ...]
 *
 *   -r HZ         mode to set, by refresh rate (default: the fastest)
 *   -n            leave VRR_ENABLED off (fixed refresh rate, for comparison)
 *   -g CHIP:LINE  count the panel's TE pulses on this GPIO, e.g.
 *                 /dev/gpiochip0:83 (one rising edge per frame on the panel)
 *   PHASE         FPS:SECONDS (page flips at that rate), idle:SECONDS (no
 *                 flips), or jitter:SECONDS (flips 5..60 ms apart)
 *
 * Needs DRM master: run it as root from a text VT (chvt) while the
 * compositor's session is inactive. Each flip redraws a moving bar, so a torn
 * or skipped frame is visible. Per phase it prints the flips made, the rate
 * of the flip timestamps, how long after the commit the flip's timestamp and
 * its event came, and from TE the frames the panel really got with the
 * longest gap between two of them.
 */
#define _GNU_SOURCE
#include <errno.h>
#include <fcntl.h>
#include <poll.h>
#include <stdbool.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>
#include <unistd.h>
#include <sys/ioctl.h>
#include <sys/mman.h>
#include <linux/gpio.h>
#include <xf86drm.h>
#include <xf86drmMode.h>

#define MAXS 20000

static int fd, te_fd = -1;
static uint32_t conn_id, crtc_id, plane_id;
static drmModeModeInfo mode;
static struct fb { uint32_t id, handle, pitch; uint8_t *map; size_t size; int bar; } fb[2];
static bool flip_pending;
static int64_t flip_ts, flip_arrival;
static uint32_t flip_seq;
static int64_t te[MAXS];
static int n_te;

static int64_t now_ns(void)
{
	struct timespec ts;

	clock_gettime(CLOCK_MONOTONIC, &ts);
	return ts.tv_sec * 1000000000LL + ts.tv_nsec;
}

static void die(const char *what)
{
	fprintf(stderr, "vrr-kms: %s: %s\n", what, strerror(errno));
	exit(1);
}

static uint32_t prop_id(uint32_t obj, uint32_t type, const char *name, uint64_t *value)
{
	drmModeObjectProperties *props = drmModeObjectGetProperties(fd, obj, type);
	uint32_t id = 0;

	for (uint32_t i = 0; props && i < props->count_props; i++) {
		drmModePropertyRes *p = drmModeGetProperty(fd, props->props[i]);

		if (p && !strcmp(p->name, name)) {
			id = p->prop_id;
			if (value)
				*value = props->prop_values[i];
		}
		drmModeFreeProperty(p);
	}
	drmModeFreeObjectProperties(props);
	return id;
}

static void add(drmModeAtomicReq *req, uint32_t obj, uint32_t type, const char *name, uint64_t v)
{
	uint32_t id = prop_id(obj, type, name, NULL);

	if (!id) {
		fprintf(stderr, "vrr-kms: no property %s\n", name);
		exit(1);
	}
	if (drmModeAtomicAddProperty(req, obj, id, v) < 0)
		die("drmModeAtomicAddProperty");
}

static void make_fb(struct fb *f)
{
	struct drm_mode_create_dumb c = { .width = mode.hdisplay, .height = mode.vdisplay, .bpp = 32 };
	struct drm_mode_map_dumb m = { 0 };

	if (drmIoctl(fd, DRM_IOCTL_MODE_CREATE_DUMB, &c))
		die("create dumb buffer");
	f->handle = c.handle;
	f->pitch = c.pitch;
	f->size = c.size;
	if (drmModeAddFB(fd, mode.hdisplay, mode.vdisplay, 24, 32, c.pitch, c.handle, &f->id))
		die("drmModeAddFB");
	m.handle = c.handle;
	if (drmIoctl(fd, DRM_IOCTL_MODE_MAP_DUMB, &m))
		die("map dumb buffer");
	f->map = mmap(NULL, c.size, PROT_READ | PROT_WRITE, MAP_SHARED, fd, m.offset);
	if (f->map == MAP_FAILED)
		die("mmap");
	memset(f->map, 0xff, c.size);
	f->bar = -1;
}

/* A black bar on white that moves by its width with every frame */
static void draw(struct fb *f, unsigned int frame)
{
	const int w = 48;
	int x = (frame * w) % (mode.hdisplay - w);

	for (int y = 0; y < mode.vdisplay; y++) {
		uint32_t *row = (uint32_t *)(f->map + (size_t)y * f->pitch);

		if (f->bar >= 0)
			memset(row + f->bar, 0xff, w * 4);
		memset(row + x, 0, w * 4);
	}
	f->bar = x;
}

static void flip_handler(int dfd, unsigned int seq, unsigned int sec, unsigned int usec,
			 unsigned int crtc, void *data)
{
	flip_ts = sec * 1000000000LL + usec * 1000LL;
	flip_arrival = now_ns();
	flip_seq = seq;
	flip_pending = false;
}

/* Wait until `until`, or until the pending flip has completed if until is 0 */
static void wait_events(int64_t until)
{
	drmEventContext ev = { .version = 3, .page_flip_handler2 = flip_handler };
	struct pollfd p[2] = { { .fd = fd, .events = POLLIN }, { .fd = te_fd, .events = POLLIN } };

	for (;;) {
		int64_t t = now_ns();
		int ms;

		if (until ? t >= until : !flip_pending)
			return;
		ms = until ? (until - t + 999999) / 1000000 : 1000;
		if (poll(p, te_fd >= 0 ? 2 : 1, ms) < 0 && errno != EINTR)
			die("poll");
		if (p[0].revents & POLLIN)
			drmHandleEvent(fd, &ev);
		if (te_fd >= 0 && (p[1].revents & POLLIN)) {
			struct gpio_v2_line_event e[64];
			ssize_t n = read(te_fd, e, sizeof(e));

			for (int i = 0; i < n / (ssize_t)sizeof(e[0]) && n_te < MAXS; i++)
				te[n_te++] = e[i].timestamp_ns;
		}
		if (!until && t > flip_arrival + 3000000000LL && flip_pending) {
			fprintf(stderr, "vrr-kms: no flip event for 3 s\n");
			exit(1);
		}
	}
}

static int cmp64(const void *a, const void *b)
{
	int64_t x = *(const int64_t *)a, y = *(const int64_t *)b;

	return x < y ? -1 : x > y;
}

static void phase(const char *spec, unsigned int *frame)
{
	static int64_t lat[MAXS], arr[MAXS];
	char name[16] = "";
	double secs = 0, fps = 0;
	int64_t start, end, next, first_ts = 0, last_ts = 0;
	uint32_t first_seq = 0, last_seq = 0;
	int n = 0, te0;
	unsigned int seed = 1;

	if (sscanf(spec, "%15[^:]:%lf", name, &secs) != 2 || secs <= 0) {
		fprintf(stderr, "vrr-kms: bad phase %s\n", spec);
		exit(1);
	}
	if (strcmp(name, "idle") && strcmp(name, "jitter"))
		fps = atof(name);

	wait_events(now_ns() + 50000000);	/* let the last frame out */
	te0 = n_te;
	start = next = now_ns();
	end = start + (int64_t)(secs * 1e9);

	while (now_ns() < end) {
		drmModeAtomicReq *req;
		struct fb *f = &fb[*frame & 1];
		int64_t t;

		if (!strcmp(name, "idle")) {
			wait_events(end);
			break;
		}
		draw(f, *frame);
		wait_events(next);
		req = drmModeAtomicAlloc();
		add(req, plane_id, DRM_MODE_OBJECT_PLANE, "FB_ID", f->id);
		t = now_ns();
		flip_pending = true;
		flip_arrival = t;
		if (drmModeAtomicCommit(fd, req, DRM_MODE_PAGE_FLIP_EVENT | DRM_MODE_ATOMIC_NONBLOCK, NULL))
			die("page flip");
		drmModeAtomicFree(req);
		wait_events(0);
		if (n < MAXS) {
			lat[n] = flip_ts - t;
			arr[n] = flip_arrival - t;
		}
		if (!n) {
			first_ts = flip_ts;
			first_seq = flip_seq;
		}
		last_ts = flip_ts;
		last_seq = flip_seq;
		n++;
		(*frame)++;
		if (fps > 0)
			next += (int64_t)(1e9 / fps);
		else
			next = now_ns() + 5000000 + rand_r(&seed) % 55000000;
		if (next < now_ns())
			next = now_ns();
	}
	wait_events(now_ns() + 20000000);

	printf("%-10s", spec);
	if (n > 1) {
		int m = n < MAXS ? n : MAXS;

		qsort(lat, m, sizeof(lat[0]), cmp64);
		qsort(arr, m, sizeof(arr[0]), cmp64);
		printf(" flips %5d = %6.2f/s (vblank count +%u)  timestamp after commit min/med/max %6.2f/%6.2f/%6.2f ms"
		       "  event after commit med/max %5.2f/%5.2f ms",
		       n, (n - 1) * 1e9 / (last_ts - first_ts), last_seq - first_seq,
		       lat[0] / 1e6, lat[m / 2] / 1e6, lat[m - 1] / 1e6, arr[m / 2] / 1e6, arr[m - 1] / 1e6);
	} else {
		printf(" flips %5d", n);
	}
	if (te_fd >= 0) {
		int64_t gap = 0, lo = INT64_MAX;
		int k = n_te - te0;

		for (int i = te0 + 1; i < n_te; i++) {
			int64_t d = te[i] - te[i - 1];

			gap = d > gap ? d : gap;
			lo = d < lo ? d : lo;
		}
		if (k > 1)
			printf("  | panel %5d frames = %6.2f Hz, frame time min/max %6.2f/%6.2f ms", k,
			       (k - 1) * 1e9 / (te[n_te - 1] - te[te0]), lo / 1e6, gap / 1e6);
		else
			printf("  | panel %d frames", k);
	}
	printf("\n");
	fflush(stdout);
	if (n_te > MAXS - 2000)
		n_te = 0;
}

static void open_te(const char *spec)
{
	struct gpio_v2_line_request req = { 0 };
	char path[64];
	unsigned int line;
	int chip;

	if (sscanf(spec, "%63[^:]:%u", path, &line) != 2) {
		fprintf(stderr, "vrr-kms: bad -g %s\n", spec);
		exit(1);
	}
	chip = open(path, O_RDONLY | O_CLOEXEC);
	if (chip < 0)
		die(path);
	req.offsets[0] = line;
	req.num_lines = 1;
	req.event_buffer_size = 1024;
	strcpy(req.consumer, "vrr-kms");
	req.config.flags = GPIO_V2_LINE_FLAG_INPUT | GPIO_V2_LINE_FLAG_EDGE_RISING;
	if (ioctl(chip, GPIO_V2_GET_LINE_IOCTL, &req))
		die("TE GPIO");
	te_fd = req.fd;
	close(chip);
}

int main(int argc, char **argv)
{
	const char *card = NULL, *def[] = { "120:2", "60:2", "30:2", "15:2", "5:3", "idle:3", "jitter:4", "120:2" };
	const char *cards[] = { "/dev/dri/card0", "/dev/dri/card1", "/dev/dri/card2" };
	drmModeRes *res = NULL;
	drmModePlaneRes *planes;
	drmModeConnector *conn = NULL;
	drmModeAtomicReq *req;
	uint64_t v = 0, capable = 0;
	uint32_t blob;
	bool vrr = true;
	int rate = 0, c, best = -1, crtc_idx = -1;
	unsigned int frame = 0;

	while ((c = getopt(argc, argv, "d:r:ng:")) != -1) {
		switch (c) {
		case 'd': card = optarg; break;
		case 'r': rate = atoi(optarg); break;
		case 'n': vrr = false; break;
		case 'g': open_te(optarg); break;
		default: return 2;
		}
	}

	for (int i = 0; i < 3 && !res; i++) {
		fd = open(card ? card : cards[i], O_RDWR | O_CLOEXEC);
		if (fd >= 0) {
			res = drmModeGetResources(fd);
			if (res && !res->count_connectors) {
				drmModeFreeResources(res);
				res = NULL;
			}
			if (!res)
				close(fd);
		}
		if (card)
			break;
	}
	if (!res)
		die("no KMS device");
	if (drmSetClientCap(fd, DRM_CLIENT_CAP_UNIVERSAL_PLANES, 1) || drmSetClientCap(fd, DRM_CLIENT_CAP_ATOMIC, 1))
		die("atomic KMS");
	if (drmSetMaster(fd))
		die("DRM master (is the compositor's VT still active?)");

	for (int i = 0; i < res->count_connectors && !conn; i++) {
		conn = drmModeGetConnector(fd, res->connectors[i]);
		if (conn && (conn->connection != DRM_MODE_CONNECTED || !conn->count_modes)) {
			drmModeFreeConnector(conn);
			conn = NULL;
		}
	}
	if (!conn)
		die("no connected connector");
	conn_id = conn->connector_id;
	for (int i = 0; i < conn->count_modes; i++) {
		int r = conn->modes[i].vrefresh;

		if (best < 0 || (rate ? abs(r - rate) < abs((int)conn->modes[best].vrefresh - rate) :
				 r > (int)conn->modes[best].vrefresh))
			best = i;
	}
	mode = conn->modes[best];

	for (int e = 0; e < conn->count_encoders && crtc_idx < 0; e++) {
		drmModeEncoder *enc = drmModeGetEncoder(fd, conn->encoders[e]);

		for (int i = 0; enc && i < res->count_crtcs; i++)
			if (enc->possible_crtcs & (1u << i)) {
				crtc_idx = i;
				break;
			}
		drmModeFreeEncoder(enc);
	}
	if (crtc_idx < 0)
		die("no CRTC");
	crtc_id = res->crtcs[crtc_idx];

	planes = drmModeGetPlaneResources(fd);
	for (uint32_t i = 0; planes && i < planes->count_planes && !plane_id; i++) {
		drmModePlane *p = drmModeGetPlane(fd, planes->planes[i]);

		if (p && (p->possible_crtcs & (1u << crtc_idx)) &&
		    prop_id(p->plane_id, DRM_MODE_OBJECT_PLANE, "type", &v) && v == DRM_PLANE_TYPE_PRIMARY)
			plane_id = p->plane_id;
		drmModeFreePlane(p);
	}
	if (!plane_id)
		die("no primary plane");

	prop_id(conn_id, DRM_MODE_OBJECT_CONNECTOR, "vrr_capable", &capable);
	printf("%s: %ux%u@%u, connector %u vrr_capable %llu, VRR_ENABLED %d\n", mode.name,
	       mode.hdisplay, mode.vdisplay, mode.vrefresh, conn_id, (unsigned long long)capable, vrr);

	make_fb(&fb[0]);
	make_fb(&fb[1]);
	draw(&fb[1], 0);

	if (drmModeCreatePropertyBlob(fd, &mode, sizeof(mode), &blob))
		die("mode blob");
	req = drmModeAtomicAlloc();
	add(req, conn_id, DRM_MODE_OBJECT_CONNECTOR, "CRTC_ID", crtc_id);
	add(req, crtc_id, DRM_MODE_OBJECT_CRTC, "MODE_ID", blob);
	add(req, crtc_id, DRM_MODE_OBJECT_CRTC, "ACTIVE", 1);
	add(req, crtc_id, DRM_MODE_OBJECT_CRTC, "VRR_ENABLED", vrr);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "FB_ID", fb[1].id);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "CRTC_ID", crtc_id);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "SRC_X", 0);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "SRC_Y", 0);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "SRC_W", (uint64_t)mode.hdisplay << 16);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "SRC_H", (uint64_t)mode.vdisplay << 16);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "CRTC_X", 0);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "CRTC_Y", 0);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "CRTC_W", mode.hdisplay);
	add(req, plane_id, DRM_MODE_OBJECT_PLANE, "CRTC_H", mode.vdisplay);
	if (drmModeAtomicCommit(fd, req, DRM_MODE_ATOMIC_ALLOW_MODESET, NULL))
		die("modeset");
	drmModeAtomicFree(req);
	wait_events(now_ns() + 500000000);
	n_te = 0;

	if (optind == argc)
		for (unsigned int i = 0; i < sizeof(def) / sizeof(def[0]); i++)
			phase(def[i], &frame);
	for (int i = optind; i < argc; i++)
		phase(argv[i], &frame);

	req = drmModeAtomicAlloc();
	add(req, crtc_id, DRM_MODE_OBJECT_CRTC, "VRR_ENABLED", 0);
	if (drmModeAtomicCommit(fd, req, 0, NULL))
		die("VRR off");
	drmModeAtomicFree(req);
	drmDropMaster(fd);
	return 0;
}
