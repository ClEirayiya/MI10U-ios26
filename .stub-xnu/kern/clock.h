#ifndef _KERN_CLOCK_H
#define _KERN_CLOCK_H
#include <stdint.h>
#define NSEC_PER_SEC 1000000000ULL
#define NSEC_PER_MSEC 1000000ULL
#define NSEC_PER_USEC 1000ULL
typedef uint64_t clock_sec_t;
typedef uint32_t clock_usec_t;
extern uint64_t mach_absolute_time(void);
extern void delay_for_interval(uint64_t, uint64_t);
extern void clock_interval_to_deadline(uint32_t interval,
    uint32_t given_units, uint64_t *result);
extern void clock_interval_to_absolutetime_interval(uint32_t interval,
    uint32_t given_units, uint64_t *result);
extern void nanoseconds_to_absolutetime(uint64_t, uint64_t *);
extern void absolutetime_to_nanoseconds(uint64_t, uint64_t *);
extern void clock_get_calendar_microtime(clock_sec_t *, clock_usec_t *);
#endif
