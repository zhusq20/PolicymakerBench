"""Post-hoc controls. Two firm-side conventions crossed with three income tax bases."""

BUSINESS = [
    """def purchase(old, software, staff):
    return 0.5 * (b if staff == 1 else a)
def employer(pay, invoice, software, hire):
    retained = (0.30*c - 0.15)*pay + 0.8*d*min(pay,invoice)
    return (0.30*e - 0.15)*pay if hire == 1 else retained
""",
    """def purchase(old, software, staff):
    return 0 if staff == 1 else 0.5*a
def employer(pay, invoice, software, hire):
    rate = b if pay <= C else c
    retained = (0.30*rate - 0.15)*min(pay,C) + 0.8*d*min(pay,invoice)
    return (0.30*e - 0.15)*pay if hire == 1 else retained
""",
]
HOUSEHOLDS = [
    """    wage = 0.8*g*C - h*pay
    displaced = (2*i-1)*C + (2*j-1)*min(old,C)
    return wage + displaced if lost == 1 else wage
""",
    """    grant = 0.8*C*(h if lost == 1 else g)
    return 0.65*i*C if pay == 0 else grant-j*pay
""",
    """    tax = h if lost == 1 else g
    return 0.65*i*C if pay == 0 else 0.8*j*C-tax*pay
""",
]
MATCHED = {
    f"Cross{i}{j}": firm
    + """def owner(div):
    return 0.35*f*div
def person(old, pay, lost):
"""
    + person
    for i, firm in enumerate(BUSINESS, 1)
    for j, person in enumerate(HOUSEHOLDS, 1)
}
