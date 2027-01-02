"""The ten demo problems used by ``manage.py seed``.

Each problem has a Python reference solution, starter code in all three languages, and ten
inputs (the first two become public examples). Expected outputs are produced by ``solve``,
and the seed then publishes each problem through the real sandbox gate, which runs the
reference solution and refuses to publish if any output differs.
"""

import random

STARTERS = {
    "python": "import sys\n\ndef main():\n    data = sys.stdin.read().split()\n    # your code here\n\nmain()\n",
    "cpp": "#include <bits/stdc++.h>\nusing namespace std;\n\nint main() {\n    // your code here\n    return 0;\n}\n",
    "javascript": "const data = require('fs').readFileSync(0, 'utf8').trim().split(/\\s+/);\n// your code here\n",
}


def _rng(seed):
    return random.Random(seed)


def _ints(seed, count, low, high):
    rng = _rng(seed)
    return [rng.randint(low, high) for _ in range(count)]


PROBLEMS = [
    {
        "slug": "sum-two", "title": "Sum of Two Numbers", "difficulty": "beginner",
        "statement": "Read two integers **a** and **b** and print their sum.",
        "input_format": "One line with two integers a and b.", "output_format": "One integer: a + b.",
        "constraints": "-10^9 <= a, b <= 10^9",
        "reference": "a, b = map(int, input().split())\nprint(a + b)\n",
        "solve": lambda s: f"{sum(map(int, s.split()))}\n",
        "inputs": ["2 3\n", "-5 12\n", "0 0\n", "1000000000 1000000000\n", "-1000000000 -1000000000\n",
                   "7 -7\n", "123456789 987654321\n", "-1 1\n", "999999999 1\n", "42 58\n"],
    },
    {
        "slug": "max-list", "title": "Largest Number", "difficulty": "beginner",
        "statement": "Given a list of integers, print the largest one.",
        "input_format": "First line n. Second line n integers.", "output_format": "The maximum value.",
        "constraints": "1 <= n <= 10^5, |x| <= 10^9",
        "reference": "n = int(input())\nprint(max(map(int, input().split())))\n",
        "solve": lambda s: f"{max(map(int, s.split()[1:]))}\n",
        "inputs": ["3\n1 5 2\n", "4\n-3 -1 -7 -2\n", "1\n9\n", "5\n0 0 0 0 0\n", "2\n-1000000000 1000000000\n",
                   "6\n4 4 9 9 1 2\n", "3\n7 6 5\n",
                   # Maximum size: n = 10^5 at the full value range (about 1.04 MB, inside the runner's 1.1 MB stdin cap).
                   "100000\n" + " ".join(map(str, _ints(1, 10**5, -10**9, 10**9))) + "\n",
                   "5\n-5 -4 -3 -2 -1\n", "3\n2 3 1\n"],
    },
    {
        "slug": "reverse-string", "title": "Reverse a String", "difficulty": "beginner",
        "statement": "Print the given word reversed.",
        "input_format": "One line with a word of lowercase letters.", "output_format": "The reversed word.",
        "constraints": "1 <= length <= 10^5",
        "reference": "print(input().strip()[::-1])\n",
        "solve": lambda s: s.strip()[::-1] + "\n",
        "inputs": ["hello\n", "abc\n", "a\n", "racecar\n", "ab\n", "zyxwvu\n", "level\n",
                   "".join(_rng(2).choice("abcdefghij") for _ in range(100000)) + "\n", "judge\n", "python\n"],
    },
    {
        "slug": "count-vowels", "title": "Count Vowels", "difficulty": "beginner",
        "statement": "Count the vowels (a, e, i, o, u) in a line of lowercase text.",
        "input_format": "One line of lowercase letters and spaces.", "output_format": "The number of vowels.",
        "constraints": "1 <= length <= 10^5",
        "reference": "print(sum(ch in 'aeiou' for ch in input()))\n",
        "solve": lambda s: f"{sum(ch in 'aeiou' for ch in s.rstrip(chr(10)))}\n",
        "inputs": ["hello world\n", "rhythm\n", "aeiou\n", "x\n", "a e i o u\n", "programming is fun\n", "bcd fgh\n",
                   "".join(_rng(3).choice("abcde ") for _ in range(100000)) + "\n", "queue\n", "zzz a\n"],
    },
    {
        "slug": "fizzbuzz", "title": "FizzBuzz", "difficulty": "easy",
        "statement": "For each i from 1 to n print Fizz if i is divisible by 3, Buzz if by 5, FizzBuzz if by both, "
                     "otherwise i.",
        "input_format": "One integer n.", "output_format": "n lines.", "constraints": "1 <= n <= 10^4",
        "reference": ("n = int(input())\nfor i in range(1, n + 1):\n"
                      "    print('FizzBuzz' if i % 15 == 0 else 'Fizz' if i % 3 == 0 else 'Buzz' if i % 5 == 0 else i)\n"),
        "solve": lambda s: "".join(
            ("FizzBuzz" if i % 15 == 0 else "Fizz" if i % 3 == 0 else "Buzz" if i % 5 == 0 else str(i)) + "\n"
            for i in range(1, int(s) + 1)),
        "inputs": ["5\n", "15\n", "1\n", "3\n", "10\n", "30\n", "2\n", "10000\n", "45\n", "16\n"],
    },
    {
        "slug": "factorial-mod", "title": "Factorial Modulo", "difficulty": "easy",
        "statement": "Print n! modulo 1000000007.",
        "input_format": "One integer n.", "output_format": "n! mod 1000000007.", "constraints": "0 <= n <= 10^6",
        "reference": "n = int(input())\nr = 1\nfor i in range(2, n + 1):\n    r = r * i % 1000000007\nprint(r)\n",
        "solve": None,  # filled in below
        "inputs": ["5\n", "10\n", "0\n", "1\n", "20\n", "100\n", "1000\n", "1000000\n", "13\n", "999999\n"],
    },
    {
        "slug": "palindrome", "title": "Palindrome Check", "difficulty": "easy",
        "statement": "Print YES if the word reads the same forwards and backwards, otherwise NO.",
        "input_format": "One word.", "output_format": "YES or NO.", "constraints": "1 <= length <= 10^5",
        "reference": "s = input().strip()\nprint('YES' if s == s[::-1] else 'NO')\n",
        "solve": lambda s: ("YES" if s.strip() == s.strip()[::-1] else "NO") + "\n",
        "inputs": ["level\n", "judge\n", "a\n", "ab\n", "aa\n", "abcba\n", "abccba\n",
                   "a" * 50000 + "b" + "a" * 49999 + "\n", "abca\n", "noon\n"],
    },
    {
        "slug": "fibonacci-mod", "title": "Fibonacci Modulo", "difficulty": "medium",
        "statement": "F(0)=0, F(1)=1, F(n)=F(n-1)+F(n-2). Print F(n) modulo 1000000007.",
        "input_format": "One integer n.", "output_format": "F(n) mod 1000000007.", "constraints": "0 <= n <= 10^6",
        "reference": ("n = int(input())\na, b = 0, 1\nfor _ in range(n):\n    a, b = b, (a + b) % 1000000007\n"
                      "print(a)\n"),
        "solve": None,
        "inputs": ["10\n", "1\n", "0\n", "2\n", "50\n", "90\n", "1000\n", "1000000\n", "500000\n", "7\n"],
    },
    {
        "slug": "sort-numbers", "title": "Sort Numbers", "difficulty": "easy",
        "statement": "Print the given integers in non-decreasing order, separated by spaces.",
        "input_format": "First line n. Second line n integers.", "output_format": "The sorted integers.",
        "constraints": "1 <= n <= 10^5, |x| <= 10^9",
        "reference": "n = int(input())\nprint(*sorted(map(int, input().split())))\n",
        "solve": lambda s: " ".join(map(str, sorted(map(int, s.split()[1:])))) + "\n",
        "inputs": ["3\n3 1 2\n", "5\n5 -1 3 -1 0\n", "1\n7\n", "4\n1 2 3 4\n", "4\n4 3 2 1\n", "3\n0 0 0\n",
                   "2\n1000000000 -1000000000\n",
                   # Maximum n = 10^5. Values stay within 10^6 so the sorted output (about 0.74 MB) is well
                   # under the runner's 1 MiB output cap; the full value range is tested in the case above.
                   "100000\n" + " ".join(map(str, _ints(4, 10**5, -10**6, 10**6))) + "\n", "6\n2 2 1 1 3 3\n",
                   "3\n-5 10 -5\n"],
    },
    {
        "slug": "word-count", "title": "Count Words", "difficulty": "beginner",
        "statement": "Print how many words (separated by whitespace) the input contains.",
        "input_format": "Text over one or more lines.", "output_format": "The number of words.",
        "constraints": "Total length <= 10^5",
        "reference": "import sys\nprint(len(sys.stdin.read().split()))\n",
        "solve": lambda s: f"{len(s.split())}\n",
        "inputs": ["hello world\n", "one\ntwo three\n", "single\n", "   spaced    out   words  \n", "a b c d e f\n",
                   "line1\n\nline3\n", "x\n",
                   # Maximum size: 50,000 words, exactly 10^5 characters with the newline.
                   " ".join("w" for _ in range(50000)) + "\n", "tabs\tand\tspaces here\n", "the quick brown fox\n"],
    },
]


def _factorial_mod(s):
    result = 1
    for i in range(2, int(s) + 1):
        result = result * i % 1000000007
    return f"{result}\n"


def _fib_mod(s):
    a, b = 0, 1
    for _ in range(int(s)):
        a, b = b, (a + b) % 1000000007
    return f"{a}\n"


PROBLEMS[5]["solve"] = _factorial_mod
PROBLEMS[7]["solve"] = _fib_mod
