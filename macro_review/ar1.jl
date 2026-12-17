# Statistical control for the Italian hindcast. Fit on trailing observed
# quarterly changes up to and including the forecast origin, never beyond it.
import BeforeIT as B
using Dates, Statistics
data = B.ITALY_CALIBRATION.data
dates = vec(data["quarters_num"])
@assert B.num2date(dates[1]) == DateTime(1996,3,31)
labels = (("gdp","real_gdp"),("consumption","real_household_consumption"),
          ("investment","real_fixed_capitalformation"),("unemp_pp","unemployment_rate"))
open(ARGS[1],"w") do io
    println(io,"origin,metric,h,n_changes,intercept,slope,forecast")
    for year in 2010:2016, (metric, series) in labels
        i = findfirst(==(B.date2num(DateTime(year,12,31))),dates)
        x = vec(data[series*"_quarterly"])[1:i]
        @assert all(a -> isfinite(a) && a > 0,x)
        d = metric == "unemp_pp" ? 100 .* diff(x) : diff(log.(x))
        lag, curr = d[1:end-1], d[2:end]
        b = cov(lag,curr) / var(lag)
        a = mean(curr) - b*mean(lag)
        z = d[end]
        cum = 0.0
        for h in 1:12
            z = a+b*z
            cum += z
            result = metric == "unemp_pp" ? cum : 100*expm1(cum)
            if h in (1,4,8,12)
                println(io,join((year,metric,h,length(d),a,b,result),','))
            end
        end
    end
end
