#include <stdio.h>
#include <string.h>

/* TODO: implement. Return 1 if the brackets in s are balanced and properly nested,
 * otherwise 0. A stack of open brackets runs in O(n). The empty string is valid. */
static int solve(const char *s) {
    (void)s;
    return 0;
}

static char buf[1 << 20];

int main(void) {
    if (fgets(buf, sizeof buf, stdin) == NULL) {
        buf[0] = '\0';
    }
    buf[strcspn(buf, "\r\n")] = '\0';
    printf("%s\n", solve(buf) ? "true" : "false");
    return 0;
}
