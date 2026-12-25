#!/usr/bin/env python3
# Rewrite branch() in inject_island.c to use a zero cave inside the cache's __TEXT mapping
# (single `b cave` at the function entry, 16-byte ldr x16/br x16 veneer inside the cave).
import shutil
P = '/root/xnu-src/hakios-xnu-kernel/components/island/inject_island.c'
s = open(P).read()

start = s.index('#ifndef VM_FLAGS_ANYWHERE')
end = s.index('/*\n * What SpringBoard draws the island with.')
new = r'''/*
 * The veneers live in zero padding of the cache's own executable mapping (a 16-byte run after a brk in
 * .15 __TEXT, found by scanning the stripped cache for zero runs that follow d4200020): a `b` over the
 * function's first word reaches it, and there ldr x16, #8; br x16; the address. A page of our own
 * (mach_vm_allocate) was tried first: the page comes back, vm_protect makes it r-x, and executing it
 * still raises SIGILL (rd9: every SpringBoard crash at 0x100c3d000, esr 0x2000000, an undefined
 * instruction), while words written into a cache page execute (rd8).
 */
static const struct {
	const char *name;
	uint64_t cave;
} island_caves[] = {
	{ "MGCopyAnswer", 0x1b22b5840ull },
	{ "MGGetBoolAnswer", 0x1b22b5850ull },
};

static bool
branch(const char *name, const void *to)
{
	void *at = dlsym(RTLD_DEFAULT, name);
	uint64_t where, target = (uint64_t)(uintptr_t)ptrauth_strip(to, ptrauth_key_function_pointer);
	uint64_t cave = 0;
	uint32_t veneer[4] = { 0x58000050, 0xd61f0200, (uint32_t)target, (uint32_t)(target >> 32) }; /* ldr x16, #8; br x16; target */
	int64_t delta;
	uint32_t jump;
	vm_address_t page, cavepage;
	vm_size_t len, cavelen;
	char line[160];
	size_t i;

	if (at == NULL) {
		snprintf(line, sizeof(line), "darwin: island: no %s: left alone\n", name);
		say(line);
		return false;
	}
	for (i = 0; i < sizeof(island_caves) / sizeof(island_caves[0]); i++) {
		if (strcmp(island_caves[i].name, name) == 0) {
			cave = island_caves[i].cave;
		}
	}
	if (cave == 0) {
		snprintf(line, sizeof(line), "darwin: island: %s: no cave for it: left alone\n", name);
		say(line);
		return false;
	}
	where = (uint64_t)(uintptr_t)ptrauth_strip(at, ptrauth_key_function_pointer);
	delta = (int64_t)cave - (int64_t)where;
	if ((delta & 3) != 0 || delta < -(1LL << 27) || delta >= (1LL << 27)) {
		snprintf(line, sizeof(line), "darwin: island: %s: cave %llx out of a b's reach: left alone\n", name, cave);
		say(line);
		return false;
	}
	jump = 0x14000000u | ((uint32_t)((delta >> 2) & 0x03FFFFFF)); /* b cave */

	cavepage = (vm_address_t)(cave & ~(uint64_t)(vm_page_size - 1));
	cavelen = (vm_size_t)(((cave + sizeof(veneer) + vm_page_size - 1) & ~(uint64_t)(vm_page_size - 1)) - cavepage);
	if (vm_protect(mach_task_self(), cavepage, cavelen, 0, VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY) != KERN_SUCCESS) {
		snprintf(line, sizeof(line), "darwin: island: %s: cave %llx not writable: left alone\n", name, cave);
		say(line);
		return false;
	}
	memcpy((void *)(uintptr_t)cave, veneer, sizeof(veneer));
	vm_protect(mach_task_self(), cavepage, cavelen, 0, VM_PROT_READ | VM_PROT_EXECUTE);
	sys_icache_invalidate((void *)(uintptr_t)cave, sizeof(veneer));

	page = (vm_address_t)(where & ~(uint64_t)(vm_page_size - 1));
	len = (vm_size_t)(((where + sizeof(jump) + vm_page_size - 1) & ~(uint64_t)(vm_page_size - 1)) - page);
	if (vm_protect(mach_task_self(), page, len, 0, VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY) != KERN_SUCCESS) {
		snprintf(line, sizeof(line), "darwin: island: %s not writable: left alone\n", name);
		say(line);
		return false;
	}
	memcpy((void *)(uintptr_t)where, &jump, sizeof(jump));
	vm_protect(mach_task_self(), page, len, 0, VM_PROT_READ | VM_PROT_EXECUTE);
	sys_icache_invalidate((void *)(uintptr_t)where, sizeof(jump));
	snprintf(line, sizeof(line), "darwin: island: %s at %llx: b %llx\n", name, where, cave);
	say(line);
	return true;
}

'''
s2 = s[:start] + new + s[end:]
open(P, 'w').write(s2)
print("patched", len(s), "->", len(s2))
