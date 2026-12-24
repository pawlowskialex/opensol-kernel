# DEBUG ONLY. Build against a kernel build tree, e.g.
#   make -C /work/wt/dts O=/work/build/opensol84 M=$PWD modules
# Rename (NAME=opensol_vdec_dbg2) to load a changed copy: module unloading is off.
NAME ?= opensol_vdec_dbg
obj-m += $(NAME).o
ifneq ($(NAME),opensol_vdec_dbg)
$(obj)/$(NAME).c: $(src)/opensol_vdec_dbg.c
	cp $< $@
endif
