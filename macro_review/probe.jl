# One process per pinned source tree. Do not load two copies of BeforeIT in a session.
import BeforeIT as B
using Random, Statistics, Dates, LinearAlgebra
BLAS.set_num_threads(1)

const variant = ARGS[1]
const reps = parse(Int, ARGS[2])
const scale = parse(Float64, ARGS[3])
const outdir = ARGS[4]
const base_seed = 271828
const hrz = 12
const fields = (:real_gdp, :real_household_consumption, :real_fixed_capitalformation)
const labels = ("gdp", "consumption", "investment")
const basename_out = joinpath(outdir, variant)

# A single controlled intervention on v0.6.0. Use a more specific method in
# this process only. The tagged source on disk stays untouched.
if variant == "elementwise"
    function B.desired_capital_material_employment(f::B.Firms, demand::AbstractVector)
        q = min.(demand, f.K_i .* f.kappa_i)
        return f.delta_i ./ f.kappa_i .* q, q ./ f.beta_i, max.(1., round.(q ./ f.alpha_bar_i))
    end
end

unemp(m) = count(iszero, m.w_act.O_h) / length(m.w_act.O_h)
function account(m)
    d = m.data
    income = d.nominal_gva[end] - d.compensation_employees[end] -
             d.operating_surplus[end] - d.taxes_production[end]
    expgap = d.nominal_gdp[end] - d.nominal_household_consumption[end] -
             d.nominal_government_consumption[end] - d.nominal_capitalformation[end] -
             d.nominal_exports[end] + d.nominal_imports[end]
    # On a031602, get_accounting_identity_banks adds a vector to a scalar.
    # Aggregate reserves for this diagnostic only, without modifying model state.
    if hasproperty(m, :banks)
        deposits = sum(m.w_act.D_h) + sum(m.w_inact.D_h) + sum(m.firms.D_h) + sum(m.banks.D_h)
        cb_gap = m.cb.E_CB + m.rotw.D_RoW - m.gov.L_G + sum(m.banks.D_k)
        bank_gap = sum(m.firms.D_i) + deposits + sum(m.banks.E_k) - sum(m.firms.L_i) - sum(m.banks.D_k)
        bank = (cb_gap, bank_gap)
    else
        bank = B.get_accounting_identity_banks(m)
    end
    return abs.((income, expgap, bank...)) ./ abs(d.nominal_gdp[end])
end

function baseline(io, name, b, seed, periods)
    Random.seed!(seed)
    m = B.Model(deepcopy(b.parameters), deepcopy(b.initial_conditions))
    f = m.firms
    k0 = sum(f.K_i)
    employed0 = sum(f.N_i)
    vacmax = 0
    for t in 0:periods
        if t > 0
            B.run!(m, 1; parallel=false)
            vacant = sum(max.(0, f.N_d_i .- f.N_i))
            vacmax = max(vacmax, min(vacant, count(iszero, m.w_act.O_h)))
        end
        u = unemp(m)
        gap = account(m)
        @assert sum(f.N_i) == count(>(0), m.w_act.O_h)
        @assert all(isfinite, (u, gap..., m.data.real_gdp[end]))
        if t in (0,1,4,8,12,16,20,24,40)
            println(io,join((variant, name, seed, t, length(unique(f.G_i)), length(f.N_i),
                 length(m.w_act.O_h), u, sum(f.N_i)/employed0, sum(f.K_i)/k0,
                 m.data.real_gdp[end]/m.data.real_gdp[1], vacmax, gap...), ','))
        end
    end
end

function backtest(io,y)
    date = DateTime(y,12,31)
    cal = deepcopy(B.ITALY_CALIBRATION)
    Random.seed!(base_seed + y)
    params, init = B.get_params_and_initial_conditions(cal,date;scale=scale)
    # Only allow the observed prefix of the three exogenous series into Model().
    for k in ("C_G", "C_E", "Y_I")
        init[k] = vec(init[k])[1:Int(params["T_prime"])]
    end
    data = cal.data
    i = findfirst(==(B.date2num(date)), vec(data["quarters_num"]))
    @assert B.num2date(data["quarters_num"][i+hrz]) == DateTime(y+3,12,31)
    actual = [vec(data[string(var,"_quarterly")]) for var in fields]
    actual_u = vec(data["unemployment_rate_quarterly"])
    @assert 0 < actual_u[i] < 1
    for r in 1:reps
        seed = base_seed + 1000*y + r
        Random.seed!(seed)
        m = B.Model(deepcopy(params),deepcopy(init))
        u0 = unemp(m)
        f = m.firms
        for t in 1:hrz
            B.run!(m, 1; parallel=false)
            @assert sum(f.N_i) == count(>(0),m.w_act.O_h)
            if t in (1,4,8,12)
                # Cumulative percent growth, unannualized. Align the initial level
                # exactly as upstream's quarterly prediction helper does.
                for (j,field) in enumerate(fields)
                    x = getproperty(m.data,field)
                    a = actual[j]
                    pred = 100*(x[end]/x[1]-1)
                    truth = 100*(a[i+t]/a[i]-1)
                    drift = 100*((a[i]/a[i-12])^(t/12)-1)
                    @assert all(isfinite,(pred,truth,drift))
                    println(io,join((variant,scale,y,seed,t,labels[j],length(f.N_i),
                        length(m.w_act.O_h),pred,truth,0.,drift,0.),','))
                end
                # Worker-only rate. Anchor changes to the observed initial rate.
                # This is a proxy, as firm owners and nonparticipants differ.
                println(io,join((variant,scale,y,seed,t,"unemp_pp",length(f.N_i),
                   length(m.w_act.O_h),100*(unemp(m)-u0),100*(actual_u[i+t]-actual_u[i]),0.,
                   100*(actual_u[i]-actual_u[i-12])*t/12,100*(u0-actual_u[i])),','))
            end
        end
    end
    flush(io)
end

if variant in ("release","main","us")
    inputs = variant == "us" ?
        [("US2024Q4",B.load_us_baseline(:structural)), ("US2026Q1",B.load_us_baseline(:nowcast))] :
        [("AT2010Q1",B.AUSTRIA2010Q1),("IT2010Q1",B.ITALY2010Q1)]
    open(basename_out*"_baseline.csv","w") do io
        println(io,"variant,baseline,seed,t,industries,firms,workers,worker_unemp,employment_ratio,capital_ratio,gdp_ratio,max_coexistence,income_gap,expenditure_gap,cb_gap,bank_gap")
        for (name,b) in inputs
            @time for r in 1:min(reps,8)
                baseline(io, name, b, base_seed+r,40)
                flush(io)
            end
            println("baseline ",name); flush(stdout)
        end
    end
end
if variant != "us"
    open(basename_out*"_paths.csv","w") do io
        println(io,"variant,scale,origin,seed,horizon,metric,firms,workers,forecast,actual,flat,drift,initial_gap_pp")
        for year in 2010:2016
            @time backtest(io,year)
            println("completed ",year); flush(stdout)
        end
    end
end
