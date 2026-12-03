import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;
import java.util.stream.Collectors;

public class Main {
    // TODO: implement. Count index pairs i < j with values[i] + values[j] == target.
    // A HashMap of values seen so far runs in O(n).
    static long solve(long target, long[] values) {
        return 0L;
    }

    public static void main(String[] args) throws Exception {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String[] tokens = in.lines().collect(Collectors.joining(" ")).trim().split("\\s+");
        int n = Integer.parseInt(tokens[0]);
        long target = Long.parseLong(tokens[1]);
        long[] values = new long[n];
        for (int i = 0; i < n; i++) {
            values[i] = Long.parseLong(tokens[2 + i]);
        }
        System.out.println(solve(target, values));
    }
}
