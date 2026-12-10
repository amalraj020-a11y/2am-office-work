import java.util.*;
import java.util.stream.*;
public class Main {
    public static void main(String[] args) {
        Scanner scanner = new Scanner(System.in);
        int n = scanner.nextInt();
        int[] values = new int[n];
        for (int i = 0; i < n; i++) values[i] = scanner.nextInt();
        long count = IntStream.range(0, n)
            .filter(i -> values[i] % 377 == 0).count();
        System.out.println(count);
    }
}
