# Standalone validation of the exact transition rule used inside BeforeIT.
# No macro initial conditions are used in this file.
using LinearAlgebra, Statistics, Random
include("src/flows.jl")
include("src/duration.jl")
include("src/market.jl")
BLAS.set_num_threads(1)
const out = joinpath(@__DIR__,"results")
const metrics = (labels..., :ur, :lfpr)
actual(r) = [100observed(r); r.ur; r.lfpr]
levels(s) = [100s[2]/(s[1]+s[2]), 100(s[1]+s[2])/sum(s)]
population(r) = [r.E,r.U,r.N]

# AR on levels fitted separately to each outcome using training pairs only.
function arfit(rows)
    y = reduce(hcat,actual.(rows))
    return [hcat(ones(length(rows)-1), v[1:end-1]) \ v[2:end] for v in eachrow(y)]
end

# Simulate the same worker and vacancy queues with the origin's employment
# plus openings as a fixed capacity. This is a separate one-month check of
# rationing and finite populations, not a forecast of firms' desired labour.
function micro(r, rule, index; paths=32)
    e,u,n = round.(Int,population(r)./10)
    v = round(Int,r.V/10)
    firms = 130
    job = [mod1.(1:e,firms); zeros(Int,u); fill(-1,n)]
    target = headcounts(job,firms)
    for k in 1:v
        target[mod1(k,firms)] += 1
    end
    sims = map(1:paths) do path
        m = Market(job,firms,10000index+path; lag_v=v)
        f = month!(m,target,rule)
        a = f.flows
        p = [a[1,2]/e,a[1,3]/e,f.switches/e,a[2,1]/u,a[2,3]/u,a[3,1]/n,a[3,2]/n]
        [100p; levels(f.finish)]
    end
    return mean(sims)
end

function evaluate(io, coef, rows, cutoff, stop)
    last = findfirst(r->r.month==cutoff, rows)
    train = rows[1:last]
    rule = fit(train)
    fixed = mean(observed.(train[2:end]))
    ar = arfit(train)
    for (j, k) in enumerate(labels)
        println(coef,join((cutoff,k,rule.beta[:,j]...,rule.bounds...,fixed[j],ar[j]...),','))
    end
    for i in last:findfirst(r->r.month==stop, rows)-1
        origin = rows[i]
        static = population(origin)
        dynamic = copy(static)
        recent = copy(static)
        anchored = local_rule(rule, @view rows[1:i])
        base = actual(origin)
        autoreg = copy(base)
        for h in 1:min(12,length(rows)-i)
            rows[i+h].month > stop && break
            # Keep openings at the origin level. Only simulated U updates.
            p = rates(rule,origin.V,dynamic[2])
            dynamic = advance(dynamic,p)
            q = rates(anchored,origin.V,recent[2])
            recent = advance(recent,q)
            static = advance(static,fixed)
            autoreg = [a+b*y for ((a,b),y) in zip(ar,autoreg)]
            h in (1,3,12) || continue
            truth = actual(rows[i+h])
            estimates = ["local"=>[100q;levels(recent)], "rule"=>[100p;levels(dynamic)], "fixed"=>[100fixed;levels(static)],
                         "last"=>base, "ar1"=>autoreg]
            h == 1 && push!(estimates,"workers"=>micro(origin,anchored,i))
            for (method, pred) in estimates, (j,name) in enumerate(metrics)
                println(io, join((cutoff,origin.month,rows[i+h].month,h,method,name,
                                  truth[j],pred[j]),','))
            end
        end
    end
end

function main()
    rows = panel()
    mkpath(out)
    open(joinpath(out,"predictions.csv"),"w") do io
        open(joinpath(out,"coefficients.csv"),"w") do coef
            println(io,"cutoff,origin,month,horizon,method,metric,actual,predicted")
            println(coef,"cutoff,flow,intercept,log_tightness,lower,upper,constant,ar_intercept,ar_slope")
            evaluate(io,coef,rows,"2007-12","2014-12")
            evaluate(io,coef,rows,"2014-12","2025-09")
        end
    end
end
abspath(PROGRAM_FILE) == (@__FILE__) && main()
