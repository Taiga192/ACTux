#define _GNU_SOURCE
#include <pthread.h>
#include <signal.h>
#include <stdint.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <sys/uio.h>
#include <time.h>

#define EXPORT __attribute__((visibility("default")))

#define STILL_ACTIVE 259
#define WAIT_TIMEOUT 0x102
#define MEM_COMMIT 0x1000
#define MEM_FREE 0x10000
#define MEM_IMAGE 0x1000000
#define PAGE_NOACCESS 0x01
#define PAGE_READONLY 0x02
#define PAGE_READWRITE 0x04
#define PAGE_EXECUTE_READ 0x20
#define PAGE_EXECUTE_READWRITE 0x40

typedef struct {
    uint64_t base_address;
    uint64_t allocation_base;
    uint32_t allocation_protect;
    uint32_t padding;
    uint64_t region_size;
    uint32_t state;
    uint32_t protect;
    uint32_t type;
    uint32_t padding2;
} memory_info;

typedef struct {
    uint64_t start;
    uint64_t end;
    char readable;
    char writable;
    char executable;
} region;

static region *regions;
static int region_count;
static time_t loaded_at;
static int loaded_pid;
static pthread_mutex_t regions_lock = PTHREAD_MUTEX_INITIALIZER;

static pid_t pid_of(void *handle)
{
    return (pid_t)(intptr_t)handle;
}

static int alive(void *handle)
{
    return kill(pid_of(handle), 0) == 0;
}

EXPORT void *OpenProcess(uint32_t access, int inherit, uint32_t pid)
{
    return (void *)(intptr_t)pid;
}

EXPORT int CloseHandle(void *handle)
{
    return 1;
}

EXPORT uint32_t WaitForSingleObject(void *handle, uint32_t milliseconds)
{
    return alive(handle) ? WAIT_TIMEOUT : 0;
}

EXPORT int GetExitCodeProcess(void *handle, uint32_t *code)
{
    *code = alive(handle) ? STILL_ACTIVE : 0;
    return 1;
}

EXPORT int ReadProcessMemory(void *handle, void *address, void *buffer, size_t size, size_t *read)
{
    struct iovec local = { buffer, size };
    struct iovec remote = { address, size };
    ssize_t count = process_vm_readv(pid_of(handle), &local, 1, &remote, 1, 0);
    if (read)
        *read = count < 0 ? 0 : (size_t)count;
    return count == (ssize_t)size;
}

static void load_regions(int pid)
{
    char path[64];
    char line[512];
    int capacity = 0;

    snprintf(path, sizeof path, "/proc/%d/maps", pid);
    FILE *maps = fopen(path, "r");
    region_count = 0;
    if (!maps)
        return;
    free(regions);
    regions = NULL;
    while (fgets(line, sizeof line, maps)) {
        uint64_t start, end;
        char permissions[8];
        if (sscanf(line, "%lx-%lx %7s", &start, &end, permissions) != 3)
            continue;
        if (region_count == capacity) {
            capacity = capacity ? capacity * 2 : 4096;
            regions = realloc(regions, capacity * sizeof(region));
        }
        regions[region_count++] = (region){ start, end, permissions[0] == 'r', permissions[1] == 'w', permissions[2] == 'x' };
    }
    fclose(maps);
    loaded_at = time(NULL);
    loaded_pid = pid;
}

static uint32_t protection(const region *r)
{
    if (!r->readable)
        return PAGE_NOACCESS;
    if (r->executable)
        return r->writable ? PAGE_EXECUTE_READWRITE : PAGE_EXECUTE_READ;
    return r->writable ? PAGE_READWRITE : PAGE_READONLY;
}

EXPORT size_t VirtualQueryEx(void *handle, void *address, memory_info *info, size_t length)
{
    int pid = pid_of(handle);
    size_t result = 0;

    pthread_mutex_lock(&regions_lock);
    if (loaded_pid != pid || time(NULL) - loaded_at > 5)
        load_regions(pid);

    uint64_t page = (uint64_t)address & ~0xfffULL;
    int low = 0, high = region_count;
    while (low < high) {
        int middle = (low + high) / 2;
        if (regions[middle].end <= page)
            low = middle + 1;
        else
            high = middle;
    }

    if (low < region_count) {
        region r = regions[low];
        memset(info, 0, sizeof *info);
        info->base_address = page;
        if (page < r.start) {
            info->region_size = r.start - page;
            info->state = MEM_FREE;
            info->protect = PAGE_NOACCESS;
        } else {
            info->allocation_base = r.start;
            info->region_size = r.end - page;
            info->state = MEM_COMMIT;
            info->protect = protection(&r);
            info->allocation_protect = info->protect;
            info->type = MEM_IMAGE;
        }
        result = sizeof *info;
    }
    pthread_mutex_unlock(&regions_lock);
    return result;
}
