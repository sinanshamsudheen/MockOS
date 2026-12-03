#include <stdio.h>
#include <stdlib.h>

/* TODO: implement. Count index pairs i < j with values[i] + values[j] == target.
 * A hash map of values seen so far runs in O(n). */
static long long solve(long long target, const long long *values, int n) {
    (void)target;
    (void)values;
    (void)n;
    return 0;
}

int main(void) {
    int n = 0;
    long long target = 0;
    if (scanf("%d %lld", &n, &target) != 2) {
        return 1;
    }
    long long *values = malloc(sizeof(long long) * (size_t)n);
    if (values == NULL) {
        return 1;
    }
    for (int i = 0; i < n; i++) {
        if (scanf("%lld", &values[i]) != 1) {
            free(values);
            return 1;
        }
    }
    printf("%lld\n", solve(target, values, n));
    free(values);
    return 0;
}
