import sys

def solve() -> None:
    data = sys.stdin.read().strip().split()
    if not data:
        return
    n = int(data[0])
    if n == 0:
        print("-")
        print(0)
        return
    s = data[1] if len(data) > 1 else ""
    keep = list(map(int, data[2:2 + n]))
    vowels = set("aeiou")
    t = "".join(s[i] for i in range(min(n, len(s))) if i < len(keep) and keep[i] == 1)
    print(t if t else "-")
    print(sum(1 for ch in t if ch in vowels))

if __name__ == "__main__":
    solve()
