# Optional CPS extension. Occupation codes 1:22, zero means no observed job.
struct CareerRule
    shares::Vector{Float64}
    median::Vector{Float64}
    deciles::Matrix{Float64}
    transition::Array{Float64,4}
    pay::Array{Float64,5}
end

function career_rule(dir=joinpath(@__DIR__,"..","careers","results"))
    rows(name) = (split(l,',') for l in readlines(joinpath(dir,name*".csv"))[2:end])
    a = zeros(22,12)
    for r in rows("occupations")
        a[parse(Int,r[1]),:] .= parse.(Float64,r[3:end])
    end
    t = zeros(22,22,3,5)
    for r in rows("transitions")
        o,g,b = parse.(Int,r[1:3])
        t[:,o,g,b+1] .= parse.(Float64,r[4:end])
    end
    p = zeros(12,4,2,3,4)
    for r in rows("wages")
        b,m,g,d = parse.(Int,r[1:4])
        p[:,b,m+1,g,d] .= parse.(Float64,r[5:end])
    end
    @assert all(>(0),a) && sum(a[:,1]) ≈ 1
    @assert all(>(0),t) && all(isapprox.(sum(t,dims=1),1))
    @assert all(>(0),p) && all(isapprox.(sum(p[1:6,:,:,:,:],dims=1),1))
    CareerRule(a[:,1],a[:,2],a[:,3:end],t,p)
end

function choice(rng,weights)
    x = rand(rng)*sum(weights)
    for j in eachindex(weights)
        x -= weights[j]
        x < 0 && return j
    end
    findlast(>(0),weights)
end

gap_band(months) = months < 3 ? 1 : months < 6 ? 2 : 3
pay_band(w) = 1+(w>=600)+(w>=900)+(w>=1400)

struct Careers
    rule::CareerRule
    rng::Xoshiro
    constrained::Bool
    scale::Float64             # dollars per 2018 week / model real quarterly wage
    occ::Vector{Int}
    old_band::Vector{Int}
    gap::Vector{Int}           # positive only after a recorded E -> U
    queue::Vector{Vector{Int}}
    previous_occ::Matrix{Int}
    changed::BitVector
    monthly_gap::Matrix{Int}
    contract::Vector{Float64}
    events::Vector{NamedTuple}
end

function Careers(b, rule, seed; constrained=true)
    rng = Xoshiro(seed)
    ids = findall(>(0),b.w_act.O_h)
    n = length(b.w_act)+length(b.w_inact)
    occ = zeros(Int,n)
    # Rank-match with CPS earnings, leaving the initial BeforeIT payroll intact.
    sampled = [choice(rng,rule.shares) for _ in ids]
    wages = [rule.deciles[k,rand(rng,1:10)] for k in sampled]
    shuffle!(rng,ids)
    sort!(ids,by=h->b.w_act.w_h[h])
    occ[ids] .= sampled[sortperm(wages)]
    scale = sum(wages)/sum(b.w_act.w_h[ids])
    Careers(rule,rng,constrained,scale,occ,zeros(Int,n),zeros(Int,n),[Int[] for _ in 1:length(b.firms)],
            zeros(Int,n,3),falses(n),zeros(Int,n,3),zeros(n),NamedTuple[])
end

# Replacements retain a vacated job's occupation. New positions draw from
# the base distribution. Posting dates remain in the market's original queues.
function post_roles!(c,prev,job,target,counts,month)
    c.previous_occ[:,mod1(month,3)] .= c.occ
    released = [Int[] for _ in c.queue]
    for h in eachindex(prev)
        if prev[h]>0 && job[h]<=0
            push!(released[prev[h]],c.occ[h])
            c.gap[h] = job[h]==0 ? 1 : 0
        end
    end
    for (i,q) in enumerate(c.queue)
        need = target[i]-counts[i]
        resize!(q,min(need,length(q)))
        shuffle!(c.rng,released[i])
        while length(q)<need
            push!(q,isempty(released[i]) ? choice(c.rng,c.rule.shares) : pop!(released[i]))
        end
    end
end

function take_role!(c,h,i,position)
    c.occ[h] = c.queue[i][position]
    deleteat!(c.queue[i],position)
end

function select_slot!(c,h,slots)
    # Request a role only after an observed displacement. If that role is
    # unavailable, redistribute probability over roles currently posted.
    c.gap[h]==0 && return (length(slots),1)
    p = @view c.rule.transition[:,c.occ[h],gap_band(c.gap[h]),1+c.old_band[h]]
    if !c.constrained
        # Counterfactual: the employer can redesign the position.
        c.queue[last(slots)][1] = choice(c.rng,p)
        return length(slots),1
    end
    available = zeros(22)
    for q in c.queue, d in q
        available[d] = p[d]
    end
    wanted = choice(c.rng,available)
    k = findlast(i->wanted in c.queue[i],slots)
    return k, findfirst(==(wanted),c.queue[slots[k]])
end

function end_month!(c,m,prev)
    @assert length.(c.queue) == length.(m.openings)
    t = mod1(m.month,3)

    c.monthly_gap[:,t] .= c.gap
    for h in eachindex(m.job)
        if m.job[h]>0
            @assert c.occ[h] in 1:22
            # The new job has no settled wage yet. If it ends this quarter,
            # use the unknown-pay transition distribution, not an older job.
            if prev[h]!=m.job[h]
                c.old_band[h] = 0
            end
            c.gap[h] = 0
        elseif prev[h]<=0 && c.gap[h]>0
            c.gap[h] += 1
        end
    end
end

function rehire_rate!(c,h,old,o,d,months,month)
    g = gap_band(months)
    b = pay_band(c.scale*old)
    dest = pay_band(c.rule.median[d])
    dist = @view c.rule.pay[:,b,1+(o!=d),g,dest]
    j = choice(c.rng,@view dist[1:6])
    ratio = dist[j+6]
    push!(c.events,(;month,h,origin=o,dest=d,months,old_band=b,old,new=old*ratio,ratio))
    return old*ratio
end

# Settle in month order, including a separation and rehire in the same
# quarter. The new real rate persists while the same employment spell lasts.
function career_payroll!(m,c)
    bill = zeros(length(m.firms))
    for t in 1:3, h in eachindex(m.lastpay)
        i = m.history[h,t]
        if i > 0
            gap = c.monthly_gap[h,t]
            if gap>0 && m.lastpay[h]>0
                o = c.previous_occ[h,t]
                d = t==3 ? c.occ[h] : c.previous_occ[h,t+1]
                c.contract[h] = rehire_rate!(c,h,m.lastpay[h],o,d,gap,m.market.month-3+t)
            elseif t>1 ? m.history[h,t-1]!=i : c.changed[h]
                c.contract[h] = 0.
            end
            w = c.contract[h]>0 ? c.contract[h] : m.firms.w_i[i]
            m.lastpay[h] = w
            m.gross[h] += w/3
            bill[i] += w/3
        elseif i == 0
            m.insured[h] += m.lastpay[h]/3
        else
            m.inactive[h] += 1/3
        end
    end
    # These means enter upstream profits, deposits, taxes and national accounts.
    for i in eachindex(bill)
        m.firms.w_i[i] = m.firms.N_i[i]>0 ? bill[i]/m.firms.N_i[i] : 0.
    end
    @assert all(isapprox.(bill,m.firms.w_i .* m.firms.N_i))
end
