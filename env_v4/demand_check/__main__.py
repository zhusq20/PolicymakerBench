from . import compare, save

if __name__ == "__main__":
    save("demand_check.csv", [compare(r) for r in (1.25, 1.5, 2.0, 2.5, 3.0)])
