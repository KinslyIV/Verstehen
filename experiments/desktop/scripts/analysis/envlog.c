// Preload diagnostic: appends each executed process's allocator variables to $ENVLOG.
// Chromium overwrites /proc/<pid>/environ with process titles, so they are read at exec.
#define _GNU_SOURCE
#include <errno.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

extern char **environ;

__attribute__((constructor)) static void log_environment(void) {
    const char *path = getenv("ENVLOG");
    FILE *out = path ? fopen(path, "a") : NULL;
    if (!out) return;
    char command[4096] = {0};
    FILE *in = fopen("/proc/self/cmdline", "r");
    size_t length = in ? fread(command, 1, sizeof command - 1, in) : 0;
    if (in) fclose(in);
    for (size_t i = 0; i + 1 < length; i++)
        if (!command[i]) command[i] = ' ';
    const char *type = strstr(command, "--type=");
    fprintf(out, "%d %.20s %s:", getpid(), type ? type : "browser-or-other",
            program_invocation_short_name);
    for (char **entry = environ; *entry; entry++)
        if (!strncmp(*entry, "MALLOC", 6)) fprintf(out, " %s", *entry);
    fputc('\n', out);
    fclose(out);
}
