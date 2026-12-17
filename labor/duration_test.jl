using LinearAlgebra, Statistics, Random
include("src/flows.jl")
include("src/duration.jl")
function duration_test()
    rows = panel()
    open(joinpath(@__DIR__,"results","duration_test.csv"),"w") do io
        println(io,"cutoff,month,slope,reported,homogeneous,duration,last")
        for (cut,stop) in (("2007-12","2014-12"),("2014-12","2025-09"))
            start = findfirst(r->r.month==cut,rows)
            train = rows[1:start]
            slope = duration_fit(train)
            rule = fit(train)
            ages = cohorts(rows,slope)
            equal = cohorts(rows,0.)
            for i in start:findfirst(r->r.month==stop, rows)-1
                r = rows[i]
                p = rates(local_rule(rule,@view(rows[1:i])),r.V,r.U)
                stay = 1-p[4]-p[5]
                frac = r.U*stay / advance([r.E,r.U,r.N],p)[2]
                a = next_cohort(equal[i],stay,frac,0.)
                b = next_cohort(ages[i],stay,frac,slope)
                println(io,join((cut,rows[i+1].month,slope,rows[i+1].long,100a[7],100b[7],r.long),','))
            end
        end
    end
end
duration_test()
