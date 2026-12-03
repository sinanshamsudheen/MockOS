import java.io.BufferedReader;
import java.io.IOException;
import java.io.InputStreamReader;
import java.nio.charset.StandardCharsets;

public class Main {
    // TODO: implement. Return true if the brackets are balanced and properly nested.
    // A stack of open brackets runs in O(n). The empty string is valid.
    static boolean solve(String s) {
        return false;
    }

    public static void main(String[] args) throws IOException {
        BufferedReader in = new BufferedReader(new InputStreamReader(System.in, StandardCharsets.UTF_8));
        String line = in.readLine();
        String s = line == null ? "" : line.trim();
        System.out.println(solve(s) ? "true" : "false");
    }
}
