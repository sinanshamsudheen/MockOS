package main

import (
	"bufio"
	"fmt"
	"os"
	"strings"
)

// solve reports whether the brackets in s are balanced and properly nested.
// The empty string is valid. TODO: implement with a stack, O(n).
func solve(s string) bool {
	_ = s
	return false
}

func main() {
	reader := bufio.NewReader(os.Stdin)
	line, _ := reader.ReadString('\n')
	s := strings.TrimRight(line, "\r\n")
	if solve(s) {
		fmt.Println("true")
	} else {
		fmt.Println("false")
	}
}
