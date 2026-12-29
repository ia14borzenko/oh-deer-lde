"""Уравнение теплопроводности u_t = a u_xx на [0, 1], u(0, t) = u(1, t) = 0, u(x, 0) = sin(pi x).
Точное решение u = exp(-a pi^2 t) sin(pi x). Явная схема (tau = r h^2 / a) и схема Кранка – Николсон
(tau = q h) на сгущающихся сетках: погрешность в момент T, число шагов, наблюдаемый порядок."""
import csv
import math

import lde_calc

p = lde_calc.params()
a, T, r, q = p["a"], p["T"], p["r"], p["q"]
N0, levels = int(p["N0"]), int(p["levels"])


def exact(x, t):
    return math.exp(-a * math.pi ** 2 * t) * math.sin(math.pi * x)


def explicit(N):
    h = 1.0 / N
    steps = math.ceil(T / (r * h * h / a))
    tau = T / steps
    k = a * tau / h ** 2
    u = [math.sin(math.pi * i * h) for i in range(N + 1)]
    for _ in range(steps):
        u = [0.0] + [u[i] + k * (u[i - 1] - 2 * u[i] + u[i + 1]) for i in range(1, N)] + [0.0]
    return max(abs(u[i] - exact(i * h, T)) for i in range(N + 1)), steps


def crank_nicolson(N):
    h = 1.0 / N
    steps = math.ceil(T / (q * h))
    tau = T / steps
    k = a * tau / (2 * h ** 2)
    u = [math.sin(math.pi * i * h) for i in range(N + 1)]
    n = N - 1
    for _ in range(steps):
        # (1 + 2k) v_i - k (v_{i-1} + v_{i+1}) = (1 - 2k) u_i + k (u_{i-1} + u_{i+1}) — прогонка
        d = [(1 - 2 * k) * u[i] + k * (u[i - 1] + u[i + 1]) for i in range(1, N)]
        cp, dp = [0.0] * n, [0.0] * n
        cp[0], dp[0] = -k / (1 + 2 * k), d[0] / (1 + 2 * k)
        for i in range(1, n):
            m = (1 + 2 * k) + k * cp[i - 1]
            cp[i] = -k / m
            dp[i] = (d[i] + k * dp[i - 1]) / m
        v = [0.0] * n
        v[-1] = dp[-1]
        for i in range(n - 2, -1, -1):
            v[i] = dp[i] - cp[i] * v[i + 1]
        u = [0.0] + v + [0.0]
    return max(abs(u[i] - exact(i * h, T)) for i in range(N + 1)), steps


rows = []
for j in range(levels):
    N = N0 * 2 ** j
    e1, s1 = explicit(N)
    e2, s2 = crank_nicolson(N)
    rows.append((N, e1, s1, e2, s2))


def sci(v):
    m, e = f"{v:.2e}".split("e")
    return f"{m.replace('.', '{,}')} \\cdot 10^{{{int(e)}}}"


with open(lde_calc.out("errors.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.writer(f, delimiter=";")
    w.writerow(["N", "h", "Шагов (явная)", "Погрешность (явная)", "Шагов (К – Н)", "Погрешность (К – Н)"])
    for N, e1, s1, e2, s2 in rows:
        w.writerow([N, f"1/{N}", s1, f"${sci(e1)}$", s2, f"${sci(e2)}$"])

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt

plt.rcParams.update({"font.family": "serif", "font.size": 12})
fig, ax = plt.subplots(figsize=(6.4, 3.0))
hs = [1.0 / r_[0] for r_ in rows]
ax.loglog(hs, [r_[1] for r_ in rows], "o-", color="black", label="явная схема")
ax.loglog(hs, [r_[3] for r_ in rows], "s--", color="gray", label="схема Кранка – Николсон")
ax.set_xticks(hs, [f"1/{r_[0]}" for r_ in rows])
ax.minorticks_off()
ax.set_xlabel("Шаг сетки h")
ax.set_ylabel("Погрешность")
ax.grid(True, which="both", alpha=0.3)
ax.legend()
fig.tight_layout()
fig.savefig(lde_calc.out("error.png"), dpi=200)


def order(i1, i2):
    return math.log(rows[-2][i1] / rows[-1][i1]) / math.log(2)


last = rows[-1]
lde_calc.save_values(N_max=last[0], err_ex=last[1], err_cn=last[3], steps_ex=last[2], steps_cn=last[4],
                     ratio=last[2] / last[4], order_ex=order(1, 1), order_cn=order(3, 3))
