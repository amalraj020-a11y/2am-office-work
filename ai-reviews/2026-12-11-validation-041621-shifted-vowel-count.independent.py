import sys

def solve() -> None:
    data = sys.stdin.read().strip().split()
    if not data:
        return
    n = int(data[0])
    if n == 0:
        print(0)
        return
    s = data[1] if len(data) > 1 else ""
    shifts = list(map(int, data[2:2 + n]))
    vowels = {0, 4, 8, 14, 20}
    count = 0
    for i in range(n):
        ch = s[i] if i < len(s) else 'a'
        shift = shifts[i] if i < len(shifts) else 0
        idx = (ord(ch) - 97 + shift) % 26
        if idx in vowels:
            count += 1
    print(count)

if __name__ == "__main__":
    solve()
