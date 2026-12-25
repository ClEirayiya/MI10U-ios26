#ifndef _PEXPERT_PEXPERT_H
#define _PEXPERT_PEXPERT_H
#include <stdint.h>
#include <stdbool.h>
typedef int boolean_t;

struct PE_Video {
    unsigned long v_baseAddr;
    unsigned long v_rowBytes;
    unsigned long v_width;
    unsigned long v_height;
    unsigned long v_depth;
    unsigned long v_display;
    unsigned long v_reserved[3];
};

struct PE_state {
    boolean_t initialized;
    struct PE_Video video;
    unsigned long deviceTreeHead;
};

extern struct PE_state PE_state;
extern boolean_t PE_parse_boot_argn(const char *arg_string, void *arg_ptr,
    int max_arg);
#endif
