/*
 * Host-side stub of sys/annibale_input.h for mingw -fsyntax-only checks.
 * The real header lives in the full XNU/annibale tree used by the build.
 */
#ifndef _SYS_ANNIBALE_INPUT_H_
#define _SYS_ANNIBALE_INPUT_H_

typedef enum {
    ANNIBALE_TOUCH_DOWN = 0,
    ANNIBALE_TOUCH_MOVE = 1,
    ANNIBALE_TOUCH_UP = 2,
} annibale_touch_type_t;

typedef enum {
    ANNIBALE_BUTTON_LOCK = 0,
    ANNIBALE_BUTTON_VOLUME_UP = 1,
    ANNIBALE_BUTTON_VOLUME_DOWN = 2,
} annibale_button_t;

enum {
    ANNIBALE_BUTTON_DOWN = 0,
    ANNIBALE_BUTTON_UP = 1,
};

extern void annibale_touch_post(int type, unsigned finger,
    unsigned x, unsigned y);

#endif /* _SYS_ANNIBALE_INPUT_H_ */
