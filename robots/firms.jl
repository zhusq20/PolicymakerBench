# Annual endpoint projection in isolation. Use the repository's firm-side rules.
include(joinpath(@__DIR__, "..", "labor", "src", "Labor.jl"))
import BeforeIT as B
using SHA
code = joinpath(dirname(pathof(B)), "agent_actions", "firms.jl")
@assert bytes2hex(sha256(read(code))) == "a79a1701ac7e35d5d2866cd8b852709e3c10dce56fac69d6b0e469009fbb3d10"

struct Plants <: B.AbstractFirms
    Q_s_i::Vector{Float64}
    alpha_bar_i::Vector{Float64}
    K_i::Vector{Float64}
    M_i::Vector{Float64}
    delta_i::Vector{Float64}
    kappa_i::Vector{Float64}
    beta_i::Vector{Float64}
    N_i::Vector{Float64}
end

function replay(q, alpha)
    @assert all(>(0),q) && all(>(0),alpha)
    # Valued in base-year production units. Sufficient materials and installed capacity.
    n = length(q)
    f = Plants(q, alpha, q, q, zeros(n), ones(n), ones(n), zeros(n))
    _, _, target = B.desired_capital_material_employment(f, q)
    f.N_i .= target
    productivity = alpha .* Labor.utilisation(f)
    produced = B.leontief_production(q, target, productivity, f.K_i, f.kappa_i, f.M_i, f.beta_i)
    @assert all(isfinite, target) && all(isfinite, produced)
    target, produced
end

@assert first(replay([100., 110., 140.], [1., 1.25, 1.25])) == [100., 88., 112.]
function run(source, destination)
    # Python packs [demand relative to baseline, output per worker in the same units].
    open(source) do input
        open(destination, "w") do output
            while !eof(input)
                n = read(input, Int64)
                q = read!(input, Vector{Float64}(undef,n))
                a = read!(input, similar(q))
                workers, production = replay(q,a)
                write(output,workers,production)
            end
        end
    end
end
run(ARGS...)
