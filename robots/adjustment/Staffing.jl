module Staffing

import BeforeIT as B
using SHA
const source = joinpath(dirname(pathof(B)), "agent_actions", "firms.jl")
@assert bytes2hex(sha256(read(source))) == "a79a1701ac7e35d5d2866cd8b852709e3c10dce56fac69d6b0e469009fbb3d10"

# A single firm at annualized rates. Inputs other than labor are unconstrained.
struct Plant <: B.AbstractFirms
    alpha_bar_i::Float64
    K_i::Float64
    kappa_i::Float64
    beta_i::Float64
    delta_i::Float64
end

Base.@kwdef struct Policy
    wait_up::Int = 2
    wait_down::Int = 3
    separation::Float64 = 0.01
    speed::Float64 = 1/3
    flex::Bool = true
    replace::Bool = false
    release::Bool = true
    instant::Bool = false
end

mutable struct Payroll
    regular::Int
    temporary::Int
    pressure::Int
    residual::Float64
end
Payroll(n::Int) = Payroll(n, 0, 0, 0.0)

function target(q, a)
    @assert q > 0 && a > 0
    _, _, desired = B.desired_capital_material_employment(Plant(a,q,1.,1.,0.), q)
    return Int(desired)
end

# Only the present month's order rate, efficiency and staffing history are used.
function step!(s::Payroll, q, a, band, policy::Policy; support=0)
    @assert 0 <= band <= 0.15 && support >= 0
    n = s.regular
    goal = target(q,a)
    gap = goal - n
    free = policy.flex ? band*n : 0.
    direction = abs(gap) <= free ? 0 : sign(gap)
    s.pressure = direction == 0 ? 0 :
        (sign(s.pressure) == direction ? s.pressure + direction : direction)
    # Accumulate fractional expected departures, never a fractional employee.
    flow = s.residual + n * policy.separation
    quits = min(floor(Int,flow), n-1)
    s.residual = flow - floor(flow)
    skipped = direction < 0 && !policy.replace ? min(quits,-gap) : 0
    hires = quits - skipped
    cuts = 0
    if policy.instant
        quits = skipped = 0
        hires = max(gap,0)
        cuts = max(-gap,0)
    elseif s.pressure > policy.wait_up
        hires += ceil(Int,policy.speed*gap)
    elseif s.pressure < -policy.wait_down && policy.release
        cuts = ceil(Int,policy.speed*(-gap-skipped))
    end
    s.regular = n + hires - quits - cuts
    arrivals = max(0,support-s.temporary)
    departures = max(0,s.temporary-support)
    s.temporary = support
    @assert s.regular >= 1 && min(n,goal) <= s.regular <= max(n,goal)
    # Installation staff occupy temporary posts, not production workstations.
    hours = if policy.flex
        min(policy.instant ? 1.5 : 1.15, q/(s.regular*a))
    else
        1.0
    end
    produced = B.leontief_production(q,s.regular,a*hours,q,1.,q,1.)
    @assert 0 < produced <= q
    return (;staff=s.regular+support,hires,quits,cuts,arrivals,departures,skipped,
            hours,produced,unfilled=max(0.,q-produced))
end

const variants = (:instant, :dynamic, :no_wait, :no_flex, :refill, :no_releases,
                  :no_import, :delay, :cost_only, :price_low, :price_high)

function rule(mode)
    mode in variants || error("unknown staffing rule")
    mode == :instant && return Policy(instant=true, separation=0.)
    mode == :no_wait && return Policy(wait_up=0,wait_down=0)
    mode == :no_flex && return Policy(flex=false)
    mode == :refill && return Policy(replace=true)
    mode == :no_releases && return Policy(release=false)
    return Policy()
end

# For pricing experiments replace the fitted demand premium with an explicit
# price response, using the same order path without an import adjustment.
function operating(mode,q,a,q0,a0,month,event,n)
    if mode == :no_import || (mode == :delay && event && month <= 6)
        return q0,a0,0
    end
    if mode in (:cost_only, :price_low, :price_high)
        elasticity = mode == :price_low ? 0.5 : mode == :price_high ? 3. : 0.
        price = max(1.,a/a0)^(-0.5)
        return q0 * price^(-elasticity),a,0
    end
    support = mode == :delay && event && 7 <= month <= 9 ? ceil(Int,n*0.02) : 0
    return q,a,support
end

function runpath(n::Int,years,band,year_end,event,mode,policy,inputs)
    s = Payroll(n)
    hires=quits=cuts=arrivals=departures=skipped=0
    first_n=first_q=last_n=last_q=0.
    worked=unfilled=orders=0.
    for y in 1:years
        q,a,q0,a0 = inputs[y]
        payroll=supply=0.
        for m in 1:12
            demand,eff,temp = operating(mode,q,a,q0,a0,(y-1)*12+m,event,n)
            r = step!(s,demand,eff,band,policy;support=temp)
            payroll += r.staff
            supply += r.produced
            hires += r.hires
            quits += r.quits
            cuts += r.cuts
            arrivals += r.arrivals
            departures += r.departures
            skipped += r.skipped
            worked += r.hours
            unfilled += r.unfilled
            orders += demand
        end
        last_n = year_end ? Float64(s.regular+s.temporary) : payroll/12
        last_q = supply/12
        if y==1
            first_n,first_q = last_n,last_q
        end
    end
    @assert s.regular+s.temporary == n+hires+arrivals-quits-cuts-departures
    return (first_n,last_n,first_q,last_q,Float64(hires),Float64(quits),Float64(cuts),
            Float64(arrivals),Float64(departures),Float64(skipped),worked/(12*years),
            unfilled/orders,Float64(s.regular+s.temporary))
end

end
