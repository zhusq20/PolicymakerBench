include("src/Labor.jl")
import .Labor as L
import BeforeIT as B
using Random, Statistics, LinearAlgebra, SHA
BLAS.set_num_threads(1)

function load_us(file)
    bytes2hex(sha256(read(file))) == "8d99e47c24e72dc05a8afa561a9b3c27cac6efc63fd046a571cee42e06d5501d" ||
        error("Unexpected US structural baseline")
    B.JLD2.load(file)
end

function check_accounts(m)
    d = m.data
    gdp = d.nominal_gdp[end]
    expenditure = gdp - d.nominal_household_consumption[end] - d.nominal_government_consumption[end] -
                  d.nominal_capitalformation[end] - d.nominal_exports[end] + d.nominal_imports[end]
    income = d.nominal_gva[end] - d.compensation_employees[end] -
             d.operating_surplus[end] - d.taxes_production[end]
    cb = m.cb.E_CB + m.rotw.D_RoW - m.gov.L_G + sum(m.banks.D_k)
    deposits = sum(sum(h.D_h) for h in (m.w_act,m.w_inact,m.firms,m.banks))
    bank = sum(m.firms.D_i) + deposits + sum(m.banks.E_k) - sum(m.firms.L_i) - sum(m.banks.D_k)
    @assert isfinite(gdp) && gdp>0 && isfinite(m.gov.L_G) && isfinite(d.real_gdp[end])
    residual = maximum(abs, (expenditure,income,cb,bank))/gdp
    @assert residual < 1e-8
    if m isa L.Economy
        @assert m.market.job == [m.w_act.O_h;m.w_inact.O_h]
        @assert m.market.count == m.base.firms.N_i
        @assert isapprox(d.wages[end],sum(m.gross)*m.agg.P_bar_HH,rtol=1e-10)
        @assert all(isfinite,m.w_act.Y_h) && all(isfinite,m.w_inact.Y_h)
    end
    residual
end

function run_path(quarter,monthly,b,seed,spec,rule,origin,periods,slope,shares)
    Random.seed!(seed)
    base = B.Model(deepcopy(b["parameters"]), deepcopy(b["initial_conditions"]))
    ratio = origin.V/origin.E
    v = round(Int, ratio*sum(base.firms.N_i))
    m = spec == "original" ? base : L.Economy(base, rule, seed+100000;
        lag_v=v, buffer=spec in ("buffer","net","duration") ? ratio : 0.,
        net=spec in ("net","duration"), slope=spec=="duration" ? slope : 0.)
    spec=="duration" && L.set_initial_spells!(m.market,shares,seed+200000)
    for q in 1:periods
        B.run!(m,1;parallel=false)
        gap = check_accounts(m)
        if m isa L.Economy
            for (t,r) in enumerate(m.ledger)
                e,u,n = r.finish
                a = r.flows
                println(monthly,join((spec,seed,3(q-1)+t,r.start...,e,u,n,r.vacancies,
                    a[1,2],a[1,3],r.switches,a[2,1],a[2,3],a[3,1],a[3,2],
                    r.posted,r.withdrawn,r.filled,r.months_open,r.forced,r.long),','))
            end
            v = m.market.lag_v
        else
            v = sum(max.(0,m.firms.N_d_i .- m.firms.N_i))
            @assert L.headcounts(m.w_act.O_h,length(m.firms)) == m.firms.N_i
        end
        e,u,n = L.stocks([m.w_act.O_h;m.w_inact.O_h])
        d = m.data
        println(quarter,join((spec,seed,q,e,u,n,v,100u/(e+u),100(e+u)/(e+u+n),100v/(e+v),
            d.real_gdp[end]/d.real_gdp[1],d.wages[end]/d.wages[1],m.gov.L_G,gap,m isa L.Economy ? m.no_trade[] : 0),','))
    end
end

function simulate(file, paths=64, periods=24)
    rows = L.panel()
    history = filter(r->r.month<="2024-12", rows)
    train = filter(r->r.month<="2014-12", history)
    global_rule = L.fit(train)
    slope = L.duration_fit(train)
    shares = last(L.cohorts(history,slope))
    anchored = L.local_rule(global_rule,history)
    b = load_us(file)
    dest = joinpath(@__DIR__,"results")
    mkpath(dest)
    open(joinpath(dest,"quarter.csv"),"w") do quarter
        open(joinpath(dest,"monthly.csv"),"w") do monthly
            println(quarter,"method,seed,q,E,U,N,V,ur,lfpr,vr,gdp_ratio,wage_ratio,debt,max_gap,no_trade")
            println(monthly,"method,seed,t,E0,U0,N0,E,U,N,V,EU,EN,switch,UE,UN,NE,NU,posted,withdrawn,filled,months_open,forced,long")
            for spec in ("original","global","local","buffer","net","duration"), path in 1:paths
                run_path(quarter,monthly,b,271828+path,spec,
                         spec=="global" ? global_rule : anchored,last(history),periods,slope,shares)
            end
        end
    end
end
abspath(PROGRAM_FILE) == (@__FILE__) && simulate(ARGS[1])
