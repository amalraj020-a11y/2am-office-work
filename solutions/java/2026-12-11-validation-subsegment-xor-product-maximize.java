import java.io.BufferedReader;
import java.io.InputStreamReader;
import java.io.PrintWriter;
import java.util.StringTokenizer;

public class Solution {
    static class Basis {
        int[] b = new int[20];
        int[] pos = new int[20];
        
        void insert(int val, int p) {
            for (int i = 19; i >= 0; i--) {
                if ((val & (1 << i)) != 0) {
                    if (b[i] == 0) {
                        b[i] = val;
                        pos[i] = p;
                        break;
                    }
                    if (p > pos[i]) {
                        int temp = b[i]; b[i] = val; val = temp;
                        int tempP = pos[i]; pos[i] = p; p = tempP;
                    }
                    val ^= b[i];
                }
            }
        }
    }

    static int LOG_N = 16;

    public static void main(String[] args) throws Exception {
        BufferedReader br = new BufferedReader(new InputStreamReader(System.in));
        StringTokenizer st = new StringTokenizer(br.readLine());
        int n = Integer.parseInt(st.nextToken());
        int q = Integer.parseInt(st.nextToken());
        
        int[] a = new int[n + 1];
        st = new StringTokenizer(br.readLine());
        for (int i = 1; i <= n; i++) {
            a[i] = Integer.parseInt(st.nextToken());
        }
        
        Basis[] stTree = new Basis[4 * (n + 1)];
        build(stTree, a, 1, 1, n);
        
        PrintWriter pw = new PrintWriter(System.out);
        for (int i = 0; i < q; i++) {
            st = new StringTokenizer(br.readLine());
            int l = Integer.parseInt(st.nextToken());
            int r = Integer.parseInt(st.nextToken());
            Basis ans = query(stTree, 1, 1, n, l, r);
            int maxXor = 0;
            for (int bit = 19; bit >= 0; bit--) {
                if ((maxXor ^ ans.b[bit]) > maxXor) {
                    maxXor ^= ans.b[bit];
                }
            }
            pw.println(maxXor);
        }
        pw.flush();
    }

    static void build(Basis[] tree, int[] a, int node, int start, int end) {
        tree[node] = new Basis();
        for (int i = start; i <= end; i++) {
            tree[node].insert(a[i], i);
        }
        if (start == end) return;
        int mid = (start + end) / 2;
        build(tree, a, 2 * node, start, mid);
        build(tree, a, 2 * node + 1, mid + 1, end);
    }

    static Basis query(Basis[] tree, int node, int start, int end, int l, int r) {
        if (r < start || end < l) {
            return new Basis();
        }
        if (l <= start && end <= r) {
            return tree[node];
        }
        int mid = (start + end) / 2;
        Basis p1 = query(tree, 2 * node, start, mid, l, r);
        Basis p2 = query(tree, 2 * node + 1, mid + 1, end, l, r);
        Basis merged = new Basis();
        for (int i = 19; i >= 0; i--) {
            if (p1.b[i] != 0) merged.insert(p1.b[i], p1.pos[i]);
            if (p2.b[i] != 0) merged.insert(p2.b[i], p2.pos[i]);
        }
        return merged;
    }
}
