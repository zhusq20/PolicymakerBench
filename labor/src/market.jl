# Employer index > 0, 0 unemployed, -1 outside the labour force.
# Index is a stable person id across transitions and across quarters.
mutable struct Market
    job::Vector{Int}
    spell::Vector{Int}
    count::Vector{Int}
    openings::Vector{Vector{Int}}  # posting month, by firm
    month::Int
    lag_v::Int
    rng::Xoshiro
end

function headcounts(job, firms)
    counts = zeros(Int, firms)
    for i in job
        i >= -1 || throw(ArgumentError("invalid state"))
        i > 0 && (counts[i] += 1)
    end
    counts
end

function Market(job, firms, seed; lag_v=0)
    Market(copy(job), Int.(job .== 0), headcounts(job, firms),
           [Int[] for _ in 1:firms], 0, lag_v, Xoshiro(seed))
end

state(i) = i > 0 ? 1 : i == 0 ? 2 : 3
stocks(job) = [count(>(0), job), count(iszero, job), count(==(-1), job)]

function month!(m::Market, target, rule; net=false, slope=0., careers=nothing)
    length(target) == length(m.count) && all(>=(0), target) || error("invalid target")
    job, cnt, rng = m.job, m.count, m.rng
    prev = copy(job)
    start = stocks(prev)
    eu, en, switch, ue, un, ne, nu = rates(rule, m.lag_v, start[2])
    exits = slope == 0 ? nothing : exit_rates(m.spell,ue,un,slope)
    m.month += 1
    seekers, movers, displaced = Int[], Int[], Int[]
    for h in eachindex(job)
        i, r = prev[h], rand(rng)
        if i > 0
            if r < eu+en
                job[h] = r < eu ? 0 : -1
                net && r < eu && push!(displaced,h)
                cnt[i] -= 1
            elseif r < eu+en+switch
                push!(movers, h)
            end
        elseif i == 0
            leave = isnothing(exits) ? ue+un : exits[min(m.spell[h],7)]
            findjob = isnothing(exits) ? ue : leave*ue/(ue+un)
            if r < findjob
                push!(seekers,h)
            elseif r < leave
                job[h] = -1
            end
        else
            r < ne ? push!(seekers, h) : r < ne+nu && (job[h] = 0)
        end
    end

    # Net out normal attrition before enforcing contractions. A person has
    # at most one transition per month. No instant recall after dismissal.
    forced = 0
    if any(cnt .> target)
        for h in randperm(rng, length(job))
            i = job[h]
            if i > 0 && cnt[i] > target[i]
                job[h] = 0
                cnt[i] -= 1
                forced += 1
            end
        end
    end
    # CPS E->U includes demand-driven layoffs. In the net specification,
    # cancel up to that many simulated exits at firms with room to retain.
    if net && forced > 0
        remaining = forced
        for h in shuffle!(rng,displaced)
            i = prev[h]
            if cnt[i] < target[i]
                job[h] = i
                cnt[i] += 1
                remaining -= 1
                remaining == 0 && break
            end
        end
    end
    posted = withdrawn = filled = months_open = 0
    old = sum(length, m.openings)
    slots = Int[]
    for (i, queue) in enumerate(m.openings)
        need = target[i]-cnt[i]
        # Withdraw newest first. Every surviving slot keeps its posting date.
        while length(queue) > need
            pop!(queue)
            withdrawn += 1
        end
        while length(queue) < need
            push!(queue, m.month)
            posted += 1
        end
        append!(slots, fill(i, need))
    end
    isnothing(careers) || post_roles!(careers,prev,job,target,cnt,m.month)
    shuffle!(rng, slots)
    # A switch opens a replacement slot at the old employer. If no other
    # employer can hire, retain the original job.
    for h in shuffle!(rng, movers)
        isempty(slots) && break
        i = job[h]
        i > 0 || continue
        k = findlast(!=(i), slots)
        isnothing(k) && continue
        j = slots[k]
        if !isnothing(careers)
            push!(careers.queue[i],careers.occ[h])
            take_role!(careers,h,j,1)
        end
        slots[k] = i
        job[h] = j
        cnt[i] -= 1
        cnt[j] += 1
        months_open += m.month - popfirst!(m.openings[j]) + 1
        push!(m.openings[i], m.month)
        posted += 1
        filled += 1
    end
    for h in shuffle!(rng, seekers)
        isempty(slots) && break
        pos = 1
        if !isnothing(careers)
            k,pos = select_slot!(careers,h,slots)
            slots[k],slots[end] = slots[end],slots[k]
            take_role!(careers,h,slots[end],pos)
        end
        j = pop!(slots)
        job[h] = j
        cnt[j] += 1
        months_open += m.month - m.openings[j][pos] + 1
        deleteat!(m.openings[j],pos)
        filled += 1
    end
    if !isnothing(careers)
        mod1(m.month,3)==1 && (careers.changed .= prev .!= job)
        end_month!(careers,m,prev)
    end
    m.lag_v = length(slots)
    flows = zeros(Int, 3, 3)
    for h in eachindex(job)
        m.spell[h] = job[h] == 0 ? m.spell[h]+1 : 0
        flows[state(prev[h]),state(job[h])] += 1
    end
    finish = stocks(job)
    @assert vec(sum(flows,dims=2)) == start && vec(sum(flows,dims=1)) == finish
    @assert headcounts(job,length(cnt)) == cnt
    @assert cnt + length.(m.openings) == target
    @assert m.lag_v == sum(length, m.openings) == old+posted-withdrawn-filled
    switches = count(h -> prev[h]>0 && job[h]>0 && prev[h]!=job[h], eachindex(job))
    @assert filled == switches+flows[2,1]+flows[3,1]
    return (; start, finish, flows, switches, posted, withdrawn, filled, forced,
             months_open, vacancies=m.lag_v, long=count(>=(7),m.spell))
end
