package main

import (
	"bufio"
	"fmt"
	"os"
)

// solve returns the maximum sum of a non-empty contiguous subarray.
// TODO: implement. Kadane's algorithm runs in O(n).
func solve(values []int64) int64 {
	_ = values
	return 0
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	var n int
	if _, err := fmt.Fscan(reader, &n); err != nil {
		return
	}
	values := make([]int64, n)
	for i := range values {
		if _, err := fmt.Fscan(reader, &values[i]); err != nil {
			return
		}
	}
	fmt.Println(solve(values))
}
