# Preserve upstream integer month-end payrolls and expose average paid months
# to the upstream quarterly production, profit, deposit and accounting methods.
struct Payroll{F} <: B.AbstractFirms
    base::F
    N_i::Vector{Float64}
end
Base.getproperty(f::Payroll, s::Symbol) =
    s === :N_i || s === :base ? getfield(f,s) : getproperty(getfield(f,:base),s)

struct Economy{M,F} <: B.AbstractModel
    base::M
    firms::F
    rule::Rule
    market::Market
    careers::Union{Nothing,Careers}
    buffer::Float64
    net::Bool
    slope::Float64
    history::Matrix{Int}
    ledger::Vector{NamedTuple}
    lastpay::Vector{Float64}
    gross::Vector{Float64}
    insured::Vector{Float64}
    inactive::Vector{Float64}
    no_trade::Base.RefValue{Int}
end
Base.getproperty(m::Economy, s::Symbol) =
    hasfield(typeof(m),s) ? getfield(m,s) : getproperty(getfield(m,:base),s)

function Economy(b, rule, seed; lag_v=0, buffer=0., net=false, slope=0., careers=nothing)
    isfinite(buffer) && buffer >= 0 || throw(ArgumentError("invalid buffer"))
    job = Int.([b.w_act.O_h; b.w_inact.O_h])
    n = length(job)
    market = Market(job, length(b.firms), seed; lag_v)
    @assert market.count == b.firms.N_i
    f = Payroll(b.firms, Float64.(market.count))
    Economy(b, f, rule, market, careers, Float64(buffer), net, Float64(slope), zeros(Int,n,3), NamedTuple[],
            [b.w_act.w_h; b.w_inact.w_h], zeros(n), zeros(n), zeros(n), Ref(0))
end

function B.search_and_matching_labour!(m::Economy)
    empty!(m.ledger)
    fill!(m.firms.N_i, 0)
    if !isnothing(m.careers)
        c = m.careers
        for h in eachindex(m.lastpay)
            if m.market.job[h]>0
                c.old_band[h] = m.lastpay[h]>0 ? pay_band(m.lastpay[h]*c.scale) : 0
            end
        end
    end
    target = copy(m.firms.N_d_i)
    if m.buffer > 0
        # Sensitivity case: permit hiring up to planned employment plus
        # openings proportional to planned employment. Conserve rounded total.
        extra = m.buffer .* target
        add = floor.(Int, extra)
        order = sortperm(extra .- add, rev=true)
        add[order[1:round(Int,sum(extra))-sum(add)]] .+= 1
        target .+= add
    end
    excess = max.(0, m.market.count .- target)
    for t in 1:3
        # Spread downsizing over the quarter in the net specification.
        cap = m.net ? target .+ fld.((3-t) .* excess, 3) : target
        push!(m.ledger, month!(m.market, cap, m.rule; net=m.net, slope=m.slope, careers=m.careers))
        m.history[:,t] .= m.market.job
        m.firms.N_i .+= m.market.count ./ 3
    end
    m.base.firms.N_i .= m.market.count
    m.base.firms.V_i .= length.(m.market.openings)
    # Original arrays remain fixed bank/customer cohorts, not current status groups.
    a = length(m.w_act)
    m.w_act.O_h .= m.market.job[1:a]
    m.w_inact.O_h .= m.market.job[a+1:end]
    return m.market.job
end

# A sole worker may leave even when the desired payroll is positive.
function utilisation(f)
    q = min.(f.Q_s_i, f.K_i .* f.kappa_i, f.M_i .* f.beta_i)
    return [f.N_i[i] == 0 ? 0. : min(1.5, q[i]/(f.N_i[i]*f.alpha_bar_i[i]))
            for i in eachindex(q)]
end
B.firms_wages(m::Economy) = m.firms.w_bar_i .* utilisation(m.firms)
function B.firms_production(m::Economy)
    f = m.firms
    B.leontief_production(f.Q_s_i, f.N_i, f.alpha_bar_i .* utilisation(f),
                          f.K_i, f.kappa_i, f.M_i, f.beta_i)
end

function B.update_workers_wages!(m::Economy)
    fill!(m.gross,0)
    fill!(m.insured,0)
    fill!(m.inactive,0)
    if !isnothing(m.careers)
        career_payroll!(m,m.careers)
    else
        for t in 1:3, h in eachindex(m.lastpay)
            i = m.history[h,t]
            if i > 0
                m.lastpay[h] = m.firms.w_i[i]
                m.gross[h] += m.lastpay[h]/3
            elseif i == 0
                m.insured[h] += m.lastpay[h]/3
            else
                m.inactive[h] += 1/3
            end
        end
    end
    a = length(m.w_act)
    m.w_act.w_h .= m.lastpay[1:a]
    m.w_inact.w_h .= m.lastpay[a+1:end]
    @assert isapprox(sum(m.gross), dot(m.firms.w_i,m.firms.N_i),rtol=1e-11)
end

function incomes(m, ids, expected)
    p = m.prop
    price = m.agg.P_bar_HH * (expected ? 1+m.agg.pi_e : 1)
    price .* ((1-p.tau_SIW)*(1-p.tau_INC) .* m.gross[ids] .+
              p.theta_UB .* m.insured[ids] .+ m.gov.sb_inact .* m.inactive[ids] .+ m.gov.sb_other)
end
B.households_income_act(m::Economy; expected=false) = incomes(m,1:length(m.w_act),expected)
B.households_income_inact(m::Economy; expected=false) =
    incomes(m,length(m.w_act)+1:length(m.lastpay),expected)

function B.gov_revenues(m::Economy)
    # Keep all upstream non-labour tax bases; replace only the wage base.
    p = m.prop
    original = invoke(B.gov_revenues, Tuple{B.AbstractModel}, m)
    old = sum(m.w_act.w_h[m.w_act.O_h .!= 0])
    rate = p.tau_SIF + p.tau_SIW + p.tau_INC*(1-p.tau_SIW)
    return original + rate * (sum(m.gross)-old) * m.agg.P_bar_HH
end

function B.gov_loans(m::Economy)
    g, p = m.gov, m.prop
    transfers = p.H*g.sb_other + sum(m.inactive)*g.sb_inact + p.theta_UB*sum(m.insured)
    return (1+m.cb.r_G)*g.L_G + transfers*m.agg.P_bar_HH + g.C_j - g.Y_G
end

# A single-firm sector can lose its entire workforce. Without a domestic
# transaction or imports the upstream quantity-weighted price is undefined.
function B.sector_specific_priceindex(m::Economy)
    f = m.firms
    value = m.rotw.P_m .* m.rotw.Q_m
    volume = copy(m.rotw.Q_m)
    for i in eachindex(f.G_i)
        g = f.G_i[i]
        value[g] += f.P_i[i]*f.Q_i[i]
        volume[g] += f.Q_i[i]
    end
    m.no_trade[] = count(iszero,volume)
    return [volume[g] == 0 ? m.agg.P_bar_g[g] : value[g]/volume[g] for g in eachindex(volume)]
end
