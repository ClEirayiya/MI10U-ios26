#ifndef _KERN_THREAD_H
#define _KERN_THREAD_H
#include <stdint.h>
typedef struct __xnu_thread *thread_t;
typedef uint32_t wait_result_t;
typedef int kern_return_t;
#define KERN_SUCCESS 0
extern kern_return_t kernel_thread_start(void (*func)(void *, wait_result_t),
    void *arg, thread_t *thread);
extern kern_return_t thread_terminate(thread_t);
extern void thread_deallocate(thread_t);
extern thread_t current_thread(void);
#endif
