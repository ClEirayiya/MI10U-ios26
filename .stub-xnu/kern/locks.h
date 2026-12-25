#ifndef _KERN_LOCKS_H
#define _KERN_LOCKS_H

struct __lck_mtx_t { int unused; };
struct __lck_grp_t { int unused; };

typedef struct __lck_mtx_t *lck_mtx_t;
typedef struct __lck_grp_t *lck_grp_t;

#define LCK_GRP_DECLARE(name, desc) struct __lck_grp_t name
#define LCK_MTX_DECLARE(name, grp) struct __lck_mtx_t name

extern void lck_mtx_lock(lck_mtx_t);
extern void lck_mtx_unlock(lck_mtx_t);
#endif
