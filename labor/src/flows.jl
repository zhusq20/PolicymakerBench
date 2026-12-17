# Each row refers to the destination month. Stocks and gross flows in thousands.
function panel(file=joinpath(@__DIR__, "..", "panel.csv"))
    lines = readlines(file)
    names = Tuple(Symbol.(split(lines[1], ',')))
    return map(lines[2:end]) do line
        fields = split(line, ',')
        NamedTuple{names}((String(fields[1]), parse.(Float64, fields[2:end])...))
    end
end

# Row-normalise stable-population flows, excluding marginal population flows.
const labels = (:EU, :EN, :switch, :UE, :UN, :NE, :NU)
function observed(r)
    e, u, n = r.EE+r.EU+r.EN, r.UE+r.UU+r.UN, r.NE+r.NU+r.NN
    return [r.EU/e, r.EN/e, r.switch, r.UE/u, r.UN/u, r.NE/n, r.NU/n]
end

struct Rule
    beta::Matrix{Float64}
    bounds::Tuple{Float64,Float64}
end

const groups = (1:3, 4:5, 6:7)
function fit(rows)
    # Least squares on log odds relative to staying (for E, same employer).
    x = [log(r.V/r.U) for r in rows[1:end-1]]
    y = reduce(hcat, observed.(rows[2:end]))
    for g in groups
        y[g,:] .= log.(y[g,:] ./ (1 .- sum(y[g,:], dims=1)))
    end
    return Rule(hcat(ones(length(x)), x) \ y', extrema(x))
end

function rates(rule::Rule, v, u)
    v >= 0 && u >= 0 || throw(ArgumentError("negative count"))
    x = clamp(log(max(v, eps()) / max(u, eps())), rule.bounds...)
    p = exp.(rule.beta' * [1., x])
    for g in groups
        p[g] ./= 1 + sum(p[g])
    end
    return p
end

function advance(stock, p)
    e, u, n = stock
    eu, en, _, ue, un, ne, nu = p
    return [e*(1-eu-en)+u*ue+n*ne, u*(1-ue-un)+e*eu+n*nu,
            n*(1-ne-nu)+e*en+u*un]
end

# Local level from the latest 12 observed months. No refitting of the slopes.
# Use log odds of the pooled mean rather than one noisy origin observation.
function local_rule(rule, history)
    length(history) >= 13 || error("need 12 transitions and their lagged stocks")
    window = history[end-12:end]
    y = mean(observed.(window[2:end]))
    x = mean(clamp(log(r.V/r.U),rule.bounds...) for r in window[1:end-1])
    beta = copy(rule.beta)
    for g in groups
        beta[1,g] .= log.(y[g] ./ (1-sum(y[g]))) .- x .* beta[2,g]
    end
    Rule(beta,rule.bounds)
end
