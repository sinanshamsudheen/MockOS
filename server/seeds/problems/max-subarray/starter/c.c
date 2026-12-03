#include <stdio.h>
#include <stdlib.h>

/* TODO: implement. Return the maximum sum of a non-empty contiguous subarray.
 * Kadane's algorithm runs in O(n). */
static long long solve(const long long *values, int n) {
    (void)values;
    (void)n;
    return 0;
}

int main(void) {
    int n = 0;
    if (scanf("%d", &n) != 1) {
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
    printf("%lld\n", solve(values, n));
    free(values);
    return 0;
}
