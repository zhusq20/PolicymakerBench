# Feasibility check only, not a calibrated hiring rule. Load in a fresh process.
import BeforeIT as B
using Random, LinearAlgebra
BLAS.set_num_threads(1)
const readiness = Ref(1.0)
const vacancy_rng = Xoshiro(0)

function B.search_and_matching_labour!(model::B.Model)
    f = model.firms
    target = copy(f.N_d_i)
    try
        # Only a fraction of newly desired positions can complete hiring each
        # quarter. Do not change layoffs. Use upstream's existing matching code.
        if readiness[] < 1.0
            for i in eachindex(target)
                n = target[i] - f.N_i[i]
                if n > 0
                    ready = count(_ -> rand(vacancy_rng) < readiness[], 1:n)
                    f.N_d_i[i] = f.N_i[i] + ready
                end
            end
        end
        return invoke(B.search_and_matching_labour!,Tuple{B.AbstractModel},model)
    finally
        f.N_d_i .= target
    end
end

function test(io, b, name, seed, p)
    Random.seed!(seed)
    Random.seed!(vacancy_rng,seed+1_000_000)
    readiness[] = p
    m = B.Model(deepcopy(b.parameters),deepcopy(b.initial_conditions))
    f, d = m.firms, m.data
    for t in 1:12
        B.run!(m,1;parallel=false)
        # Reconcile each individual employer id to the corresponding payroll.
        ids = m.w_act.O_h
        counts = zeros(Int,length(f.N_i))
        for i in ids
            if i != 0
                counts[i] += 1
            end
        end
        @assert counts == f.N_i
        v = sum(max.(0,f.N_d_i .- f.N_i))
        u = count(iszero,ids)
        gap = d.nominal_gdp[end] - d.nominal_household_consumption[end] -
              d.nominal_government_consumption[end] - d.nominal_capitalformation[end] -
              d.nominal_exports[end] + d.nominal_imports[end]
        rel = abs(gap)/abs(d.nominal_gdp[end])
        @assert rel < 1e-8 && isfinite(m.gov.L_G)
        println(io,join((name,seed,p,t,u,length(ids),v,sum(f.N_i),
                d.real_gdp[end]/d.real_gdp[1],m.gov.L_G,rel),','))
    end
end
name = ARGS[1]
b = name == "us" ? B.load_us_baseline(:structural) : B.ITALY2010Q1
open(joinpath(ARGS[2],name*"_matching.csv"),"w") do io
    println(io,"variant,seed,ready,t,unemployed,workers,vacancies,employed,gdp_ratio,gov_debt,expenditure_gap")
    for r in 1:8, p in (1.0,0.5)
        test(io,b,name,271828+r,p)
    end
end
