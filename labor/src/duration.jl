# Seven monthly observation bins, top-coded at 7. Let log odds of remaining
# unemployed rise by slope per elapsed month. Solve for a common intercept
# to keep the aggregate retention probability unchanged before rationing.
function retention(weights, stay, slope)
    0 <= stay <= 1 || error("invalid retention rate")
    (slope == 0 || stay in (0.,1.)) && return fill(stay,7)
    lo, hi = -40-6slope, 40.
    prob = zeros(7)
    for _ in 1:45
        mid = (lo+hi)/2
        for j in 1:7
            prob[j] = 1/(1+exp(-mid-slope*(j-1)))
        end
        if dot(prob,weights) < stay
            lo = mid
        else
            hi = mid
        end
    end
    prob
end

function next_cohort(shares, stay, fraction_old, slope)
    retained = shares .* retention(shares,stay,slope)
    retained .*= fraction_old/sum(retained)
    return [1-fraction_old;retained[1:5];retained[6]+retained[7]]
end

# Filter the age distribution with gross flows, never with reported durations.
function cohorts(rows,slope)
    s = [1.;zeros(6)]
    return map(rows) do r
        s = next_cohort(s, r.UU/(r.UE+r.UU+r.UN), r.UU/(r.EU+r.UU+r.NU), slope)
    end
end

function duration_fit(rows)
    # Leave the first year for initialisation.
    function loss(slope)
        path = cohorts(rows,slope)
        mean((100path[i][7]-rows[i].long)^2 for i in 13:length(rows))
    end
    argmin(loss,0.:0.025:3.)
end

function set_initial_spells!(market, shares, seed)
    ids = shuffle!(Xoshiro(seed),findall(iszero,market.job))
    cumulative = cumsum(shares)
    for (j,h) in enumerate(ids)
        market.spell[h] = searchsortedfirst(cumulative,(j-0.5)/length(ids))
    end
end

function exit_rates(spell, ue, un, slope)
    counts = zeros(7)
    for d in spell
        d > 0 && (counts[min(d,7)] += 1)
    end
    sum(counts) == 0 && return zeros(7)
    1 .- retention(counts/sum(counts),1-ue-un,slope)
end
