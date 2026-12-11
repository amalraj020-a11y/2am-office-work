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
    t_chars = []
    for i in range(n):
        if i < len(s) and i < len(keep) and keep[i] == 1:
            t_chars.append(s[i])
    t = "".join(t_chars)
    print(t if t else "-")
    print(sum(1 for ch in t if ch in vowels))

if __name__ == "__main__":
    solve()
