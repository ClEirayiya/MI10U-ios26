import io, re

path = "/root/xnu-src/hakios-xnu-kernel/components/island/inject_island.c"
src = io.open(path, encoding="utf-8").read()

start = src.index("/* the function at NAME made to branch to TO")
end = src.index("/*\n * What SpringBoard draws the island with.")
old = src[start:end]

new = '''/*
 * A page of our own within reach of WHERE's adrp: the jump at WHERE is adrp x16, STUB; br x16, and adrp reaches
 * 1 << 20 pages either way.
 */
#ifndef VM_FLAGS_ANYWHERE
#define VM_FLAGS_ANYWHERE 0x00000001
#endif
extern kern_return_t mach_vm_allocate(vm_map_t, mach_vm_address_t *, mach_vm_size_t, int);

static vm_address_t
stub_page(uint64_t where)
{
	vm_address_t page = 0;
	int i;

	for (i = 0; i < 256; i++) {
		mach_vm_address_t got = 0;
		int64_t pages;

		if (mach_vm_allocate(mach_task_self(), &got, vm_page_size, VM_FLAGS_ANYWHERE) != KERN_SUCCESS) {
			break;
		}
		pages = (int64_t)(got >> 12) - (int64_t)((where & ~(uint64_t)(vm_page_size - 1)) >> 12);
		if (pages >= -(1LL << 20) && pages < (1LL << 20)) {
			page = (vm_address_t)got;
			break;
		}
		/* out of reach: left allocated (a page, this process only), try another */
	}
	return page;
}

/* the function at NAME made to branch to TO: adrp x16, STUB; br x16, and at STUB ldr x16, #8; br x16; the address.
 * Eight bytes at NAME: the 16-byte form written over both MGCopyAnswer (8 bytes of thunk) and the MGGetBoolAnswer
 * after it, taking the second one out and faulting the first (rd8: SpringBoard at pc 58000050). */
static bool
branch(const char *name, const void *to)
{
	void *at = dlsym(RTLD_DEFAULT, name);
	uint64_t where, target = (uint64_t)(uintptr_t)ptrauth_strip(to, ptrauth_key_function_pointer);
	uint32_t veneer[4] = { 0x58000050, 0xd61f0200, (uint32_t)target, (uint32_t)(target >> 32) }; /* ldr x16, #8; br x16 */
	uint32_t jump[2];
	vm_address_t page, stub;
	vm_size_t len;
	int64_t pages;
	char line[160];

	if (at == NULL) {
		snprintf(line, sizeof(line), "darwin: island: no %s: left alone\\n", name);
		say(line);
		return false;
	}
	where = (uint64_t)(uintptr_t)ptrauth_strip(at, ptrauth_key_function_pointer);
	stub = stub_page(where);
	if (stub == 0) {
		snprintf(line, sizeof(line), "darwin: island: %s: no page within 4GB: left alone\\n", name);
		say(line);
		return false;
	}
	memcpy((void *)(uintptr_t)stub, veneer, sizeof(veneer));
	if (vm_protect(mach_task_self(), (vm_address_t)stub, vm_page_size, 0, VM_PROT_READ | VM_PROT_EXECUTE) != KERN_SUCCESS) {
		snprintf(line, sizeof(line), "darwin: island: %s: veneer page not executable: left alone\\n", name);
		say(line);
		return false;
	}
	sys_icache_invalidate((void *)(uintptr_t)stub, sizeof(veneer));

	pages = (int64_t)(stub >> 12) - (int64_t)((where & ~(uint64_t)(vm_page_size - 1)) >> 12);
	jump[0] = 0x90000010u | ((uint32_t)(pages & 3) << 29) | ((uint32_t)((pages >> 2) & 0x7ffff) << 5); /* adrp x16, stub */
	jump[1] = 0xd61f0200u; /* br x16 */

	page = (vm_address_t)(where & ~(uint64_t)(vm_page_size - 1));
	len = (vm_size_t)(((where + sizeof(jump) + vm_page_size - 1) & ~(uint64_t)(vm_page_size - 1)) - page);
	if (vm_protect(mach_task_self(), page, len, 0, VM_PROT_READ | VM_PROT_WRITE | VM_PROT_COPY) != KERN_SUCCESS) {
		snprintf(line, sizeof(line), "darwin: island: %s not writable: left alone\\n", name);
		say(line);
		return false;
	}
	memcpy((void *)(uintptr_t)where, jump, sizeof(jump));
	vm_protect(mach_task_self(), page, len, 0, VM_PROT_READ | VM_PROT_EXECUTE);
	sys_icache_invalidate((void *)(uintptr_t)where, sizeof(jump));
	return true;
}

'''

src2 = src[:start] + new + src[end:]
io.open(path, "w", encoding="utf-8").write(src2)
print("patched branch(): %d -> %d bytes" % (len(old), len(new)))
