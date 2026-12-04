#define _GNU_SOURCE
#include <fcntl.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/mman.h>
#include <sys/stat.h>
#include <sys/syscall.h>
#include <unistd.h>

#define EXPORT __attribute__((visibility("default")))
#define WINAPI __attribute__((ms_abi))

#define ARCH_SET_GS 0x1001
#define IMAGE_REL_BASED_DIR64 10

static uint8_t *image;
static uint32_t image_size;
static __thread uint8_t *thread_block;

static uint16_t read16(const uint8_t *p)
{
    uint16_t v;
    memcpy(&v, p, 2);
    return v;
}

static uint32_t read32(const uint8_t *p)
{
    uint32_t v;
    memcpy(&v, p, 4);
    return v;
}

static uint64_t read64(const uint8_t *p)
{
    uint64_t v;
    memcpy(&v, p, 8);
    return v;
}

static void enter(void)
{
    if (thread_block)
        return;
    thread_block = calloc(1, 0x2000);
    memcpy(thread_block + 0x30, &thread_block, 8);
    syscall(SYS_arch_prctl, ARCH_SET_GS, thread_block);
}

static void copy_sections(const uint8_t *file, size_t file_size, uint32_t pe)
{
    int count = read16(file + pe + 6);
    const uint8_t *section = file + pe + 24 + read16(file + pe + 20);
    for (int i = 0; i < count; i++, section += 40) {
        uint32_t virtual_size = read32(section + 8);
        uint32_t virtual_address = read32(section + 12);
        uint32_t raw_size = read32(section + 16);
        uint32_t raw_offset = read32(section + 20);
        if (raw_size > virtual_size)
            raw_size = virtual_size;
        if ((uint64_t)raw_offset + raw_size <= file_size && (uint64_t)virtual_address + raw_size <= image_size)
            memcpy(image + virtual_address, file + raw_offset, raw_size);
    }
}

static void relocate(uint32_t pe, uint64_t preferred_base)
{
    uint32_t table = read32(image + pe + 176);
    uint32_t table_size = read32(image + pe + 180);
    int64_t delta = (int64_t)((uint64_t)image - preferred_base);
    uint32_t offset = 0;
    while (offset + 8 <= table_size) {
        uint32_t page = read32(image + table + offset);
        uint32_t block_size = read32(image + table + offset + 4);
        if (block_size < 8)
            break;
        for (uint32_t k = 8; k < block_size; k += 2) {
            uint16_t entry = read16(image + table + offset + k);
            if (entry >> 12 != IMAGE_REL_BASED_DIR64)
                continue;
            uint8_t *target = image + page + (entry & 0xfff);
            uint64_t value;
            memcpy(&value, target, 8);
            value += delta;
            memcpy(target, &value, 8);
        }
        offset += block_size;
    }
}

EXPORT void *pe_map(const char *path)
{
    struct stat st;
    int fd = open(path, O_RDONLY);
    if (fd < 0 || fstat(fd, &st))
        return NULL;
    uint8_t *file = mmap(NULL, st.st_size, PROT_READ, MAP_PRIVATE, fd, 0);
    close(fd);
    if (file == MAP_FAILED)
        return NULL;

    uint32_t pe = read32(file + 60);
    image_size = read32(file + pe + 80);
    uint64_t preferred_base = read64(file + pe + 48);
    image = mmap(NULL, image_size, PROT_READ | PROT_WRITE | PROT_EXEC, MAP_PRIVATE | MAP_ANONYMOUS, -1, 0);
    if (image == MAP_FAILED)
        return NULL;
    memcpy(image, file, read32(file + pe + 84));
    copy_sections(file, st.st_size, pe);
    relocate(pe, preferred_base);
    munmap(file, st.st_size);
    return image;
}

EXPORT int GetModuleInformation(void *process, void *module, void **info, uint32_t size)
{
    info[0] = module;
    memcpy((uint8_t *)info + 8, &image_size, 4);
    info[2] = module;
    return 1;
}

static WINAPI void *oodle_malloc(size_t size, int32_t alignment)
{
    void *p = NULL;
    if (alignment < 16)
        alignment = 16;
    return posix_memalign(&p, alignment, size) ? NULL : p;
}

static WINAPI void oodle_free(void *p)
{
    free(p);
}

EXPORT void set_alloc(void *malloc_slot, void *free_slot)
{
    *(void **)malloc_slot = oodle_malloc;
    *(void **)free_slot = oodle_free;
}

typedef WINAPI int (*size_fn)(void);
typedef WINAPI int (*shared_size_fn)(int);
typedef WINAPI void (*set_window_fn)(void *, int, void *, int);
typedef WINAPI void (*train_fn)(void *, void *, void *, void *, int);
typedef WINAPI int (*decode_fn)(void *, void *, void *, int64_t, void *, int64_t);
typedef WINAPI int64_t (*encode_fn)(void *, void *, void *, int64_t, void *);

EXPORT int c_size0(void *function)
{
    enter();
    return ((size_fn)function)();
}

EXPORT int c_size1(void *function, int bits)
{
    enter();
    return ((shared_size_fn)function)(bits);
}

EXPORT void c_setwin(void *function, void *data, int bits, void *window, int size)
{
    enter();
    ((set_window_fn)function)(data, bits, window, size);
}

EXPORT void c_train(void *function, void *state, void *shared, void *pointers, void *sizes, int count)
{
    enter();
    ((train_fn)function)(state, shared, pointers, sizes, count);
}

EXPORT int c_decode(void *function, void *state, void *shared, void *compressed, long compressed_size, void *raw, long raw_size)
{
    enter();
    return ((decode_fn)function)(state, shared, compressed, compressed_size, raw, raw_size) & 0xff;
}

EXPORT long c_encode(void *function, void *state, void *shared, void *raw, long raw_size, void *compressed)
{
    enter();
    return ((encode_fn)function)(state, shared, raw, raw_size, compressed);
}

EXPORT uint32_t next_func(uint32_t rva)
{
    uint32_t pe = read32(image + 60);
    uint32_t pdata = read32(image + pe + 24 + 112 + 24);
    uint32_t pdata_size = read32(image + pe + 24 + 112 + 28);
    uint32_t best = 0xffffffff;
    for (uint32_t offset = 0; offset + 12 <= pdata_size; offset += 12) {
        uint32_t start = read32(image + pdata + offset);
        if (start > rva && start < best)
            best = start;
    }
    return best;
}
