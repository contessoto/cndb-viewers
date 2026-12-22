/* Compatibility for the pinned POSIX reader on MinGW-w64. */
#ifndef CNDB_WINDOWS_COMPAT_H
#define CNDB_WINDOWS_COMPAT_H
/* curl includes winsock2.h. Exclude the unused Windows RPC declarations,
 * which would otherwise redefine the reader's private handle_t. */
#define WIN32_LEAN_AND_MEAN
#include <stdio.h>
#include <stdlib.h>
#include <fcntl.h>
#include <io.h>
#include <sys/types.h>
#ifndef O_NONBLOCK
/* The track reader checks for regular files and reads gzip bytes. */
#define O_NONBLOCK _O_BINARY
#endif

static inline ssize_t cndb_getline(char **line, size_t *cap, FILE *input) {
    size_t used = 0;
    int ch;
    while ((ch = getc(input)) != EOF) {
        if (!*line || used + 1 >= *cap) {
            size_t next = *line && *cap ? *cap * 2 : 256;
            if (next <= used + 1) return -1;
            char *buf = realloc(*line, next);
            if (!buf) return -1;
            *line = buf;
            *cap = next;
        }
        (*line)[used++] = (char) ch;
        if (ch == '\n') break;
    }
    if (!used) return -1;
    (*line)[used] = '\0';
    return (ssize_t) used;
}
#define getline cndb_getline
#endif
