#ifndef _KERN_SCHED_PRIM_H
#define _KERN_SCHED_PRIM_H
#include <stdint.h>
#include <kern/clock.h>
#include <kern/thread.h>
#define THREAD_UNINT 1
#define THREAD_CONTINUE_NULL ((void (*)(void *, wait_result_t))0)
typedef uint32_t wait_result_t;
extern void thread_block(void (*continuation)(void *, wait_result_t));
extern kern_return_t assert_wait_deadline(void *channel, int interruptible,
    uint64_t deadline);
extern kern_return_t assert_wait_timeout(void *channel, int interruptible,
    uint64_t timeout);
#endif
