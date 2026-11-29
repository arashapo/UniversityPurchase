"""تبدیل تاریخ میلادی به شمسی بدون وابستگی خارجی."""

_G_DAY_CUMULATIVE = [0, 31, 59, 90, 120, 151, 181, 212, 243, 273, 304, 334]


def gregorian_to_jalali(gy, gm, gd):
    if gy > 1600:
        jy = 979
        gy -= 1600
    else:
        jy = 0
        gy -= 621
    gy2 = gy + 1 if gm > 2 else gy
    days = (
        365 * gy + (gy2 + 3) // 4 - (gy2 + 99) // 100 + (gy2 + 399) // 400
        - 80 + gd + _G_DAY_CUMULATIVE[gm - 1]
    )
    jy += 33 * (days // 12053)
    days %= 12053
    jy += 4 * (days // 1461)
    days %= 1461
    if days > 365:
        jy += (days - 1) // 365
        days = (days - 1) % 365
    if days < 186:
        jm = 1 + days // 31
        jd = 1 + days % 31
    else:
        jm = 7 + (days - 186) // 30
        jd = 1 + (days - 186) % 30
    return jy, jm, jd



def jalali_to_gregorian(jy, jm, jd):
    """معکوس gregorian_to_jalali با جست‌وجوی دودویی روی روزها (دقیق و ساده)."""
    import datetime

    target = (jy, jm, jd)
    lo = datetime.date(jy + 621, 1, 1)
    hi = datetime.date(jy + 622, 12, 31)
    while lo <= hi:
        mid = lo + (hi - lo) // 2
        cur = gregorian_to_jalali(mid.year, mid.month, mid.day)
        if cur == target:
            return mid.year, mid.month, mid.day
        if cur < target:
            lo = mid + datetime.timedelta(days=1)
        else:
            hi = mid - datetime.timedelta(days=1)
    raise ValueError("invalid jalali date")
