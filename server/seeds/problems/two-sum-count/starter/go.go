package main

import (
	"bufio"
	"fmt"
	"os"
)

// solve counts index pairs i < j with values[i] + values[j] == target.
// TODO: implement. A map of values seen so far runs in O(n).
func solve(target int64, values []int64) int64 {
	_ = target
	_ = values
	return 0
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	var n int
	var target int64
	if _, err := fmt.Fscan(reader, &n, &target); err != nil {
		return
	}
	values := make([]int64, n)
	for i := range values {
		if _, err := fmt.Fscan(reader, &values[i]); err != nil {
			return
		}
	}
	fmt.Println(solve(target, values))
}
