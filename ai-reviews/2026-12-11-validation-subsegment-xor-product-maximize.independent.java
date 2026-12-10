import java.io.*;
import java.util.*;

public class Main {
    static class LinearBasis {
        int[] basis = new int[20];
        void add(int x){
            for(int i=19;i>=0;i--){
                if((x&(1<<i))==0) continue;
                if(basis[i]==0){
                    basis[i]=x; break;
                }
                x ^= basis[i];
            }
        }
        int maxXor(){
            int res=0;
            for(int i=19;i>=0;i--){
                if((res^basis[i])>res) res^=basis[i];
            }
            return res;
        }
    }

    static class SegTree{
        int n; LinearBasis[] tree;
        int[] arr;
        SegTree(int[] a){
            arr=a; n=a.length-1;
            tree=new LinearBasis[4*n];
            build(1,1,n);
        }
        void build(int node,int l,int r){
            tree[node]=new LinearBasis();
            if(l==r){
                tree[node].add(arr[l]);
                return;
            }
            int m=(l+r)/2;
            build(node*2,l,m);
            build(node*2+1,m+1,r);
            merge(tree[node],tree[node*2],tree[node*2+1]);
        }
        void merge(LinearBasis dst,LinearBasis a,LinearBasis b){
            for(int i=0;i<20;i++) if(a.basis[i]!=0) dst.add(a.basis[i]);
            for(int i=0;i<20;i++) if(b.basis[i]!=0) dst.add(b.basis[i]);
        }
        LinearBasis query(int node,int l,int r,int ql,int qr){
            if(qr<l||r<ql) return new LinearBasis();
            if(ql<=l&&r<=qr) return tree[node];
            int m=(l+r)/2;
            LinearBasis left=query(node*2,l,m,ql,qr);
            LinearBasis right=query(node*2+1,m+1,r,ql,qr);
            LinearBasis res=new LinearBasis();
            merge(res,left,right);
            return res;
        }
    }

    public static void main(String[] args)throws Exception{
        BufferedReader br=new BufferedReader(new InputStreamReader(System.in));
        StringTokenizer st=new StringTokenizer(br.readLine());
        int N=Integer.parseInt(st.nextToken());
        int Q=Integer.parseInt(st.nextToken());
        int[] a=new int[N+1];
        st=new StringTokenizer(br.readLine());
        for(int i=1;i<=N;i++) a[i]=Integer.parseInt(st.nextToken());
        SegTree stree=new SegTree(a);
        StringBuilder sb=new StringBuilder();
        for(int i=0;i<Q;i++){
            st=new StringTokenizer(br.readLine());
            int l=Integer.parseInt(st.nextToken());
            int r=Integer.parseInt(st.nextToken());
            LinearBasis lb=stree.query(1,1,N,l,r);
            sb.append(lb.maxXor()).append('\n');
        }
        System.out.print(sb.toString());
    }
}
