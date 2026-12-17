# Static boundary test of desired headcount, independent of subsequent matching.
import BeforeIT as B
using Random
function check(name, b)
    Random.seed!(271829)
    m = B.Model(deepcopy(b.parameters),deepcopy(b.initial_conditions))
    f = m.firms
    _, _, wanted = B.desired_capital_material_employment(f, zeros(length(f.N_i)))
    @assert all(==(1), wanted)
    println(join((name, length(f.N_i), length(m.w_act.O_h), sum(f.N_i),
        Int(sum(wanted)), round(100*sum(wanted)/length(m.w_act.O_h), digits=3)), ','))
end
if ARGS[1] == "us"
    check("US2024Q4", B.load_us_baseline(:structural))
else
    check("AT2010Q1", B.AUSTRIA2010Q1)
    check("IT2010Q1", B.ITALY2010Q1)
end
