using Test
include("../simulate.jl")

rows = L.panel()
train = filter(r->r.month <= "2014-12", rows)
rule = L.fit(train)
@testset "CPS rows and lagged inputs" begin
    @test length(rows) == 298
    @test length(train) == 169
    @test L.observed(rows[1])[4] ≈ 1699/(1699+2643+1293)
    @test L.fit([train[1:end-1]; merge(train[end],(V=1e9,U=1.))]).beta ≈ rule.beta
    @test L.local_rule(rule,train).beta != rule.beta
    @test L.local_rule(rule,train).beta == L.local_rule(rule,train[end-12:end]).beta
    for (v,u) in ((0,0),(0,100),(100,0),(30,70))
        p = L.rates(rule,v,u)
        @test all(g->0 < sum(p[g]) < 1, L.groups)
        @test sum(L.advance([100.,50.,30.],p)) ≈ 180
    end
    @test_throws ArgumentError L.rates(rule,-1,1)
end

function certain(indices...)
    beta = zeros(2,7)
    beta[1,:] .= -100
    beta[1,collect(Int,indices)] .= 100
    return L.Rule(beta,(-1.,1.))
end

@testset "slots and state transitions" begin
    m = L.Market([1,1,0,-1],2,1)
    a = L.month!(m,[1,2],certain())
    @test (a.forced,a.posted,a.vacancies) == (1,2,2)
    @test a.finish == [1,2,1]
    b = L.month!(m,[1,1],certain())
    @test b.withdrawn == 1 && m.openings[2] == [1]
    c = L.month!(m,[1,1],certain(4))
    @test c.filled == 1 && c.months_open == 3 && c.vacancies == 0
    @test m.spell[3] == (m.job[3] == 0 ? 4 : 0)
    @test maximum(m.spell) in (3,4)
    @test_throws ErrorException L.month!(m,[-1,0],rule)
    m = L.Market([1,0,-1],2,7)
    a = L.month!(m,[1,1],certain(3,5,7))
    @test m.job == [2,-1,0] && a.switches == 1
    @test a.filled == 1 && a.posted == 2
    a = L.month!(m,[0,0],certain(4,6))
    @test a.finish == [0,2,1] && a.vacancies == 0
    a = L.month!(m,[2,2],certain(4,6))
    @test a.finish == [3,0,0] && a.filled == 3 && a.vacancies == 1
    m = L.Market([1,1,2,2,0,-1],2,28)
    twin = deepcopy(m)
    for t in 1:20
        target = [t%3,4-t%3]
        @test L.month!(m,target,rule; net=true) == L.month!(twin,target,rule; net=true)
        @test m.job == twin.job
    end
end

@testset "quarterly payroll and ledgers" begin
    b = load_us(ARGS[1])
    Random.seed!(271829)
    m = L.Economy(B.Model(b["parameters"],b["initial_conditions"]),rule,371829;lag_v=73)
    untouched = deepcopy(m)
    m.history[1,:] .= [1,0,-1]
    m.history[end,:] .= [-1,2,2]
    m.firms.w_i[1:2] .= [3,6]
    m.firms.N_i .= 0
    m.firms.N_i[1:2] .= [1/3,2/3]
    B.update_workers_wages!(m)
    @test m.gross[1] == 1 && m.insured[1] == 1 && m.inactive[1] == 1/3
    @test m.gross[end] == 4 && m.lastpay[end] == 6
    @test all(isfinite,B.firms_wages(m)) && all(iszero,B.firms_production(m)[3:end])
    m = untouched
    carried = 0
    for t in 1:12
        B.run!(m,1)
        carried += m.no_trade[]
        @test check_accounts(m) < 1e-8
        @test sum(m.firms.N_i) ≈ mean(r.finish[1] for r in m.ledger)
    end
    @test carried > 0
end

@testset "duration dependence, fixed aggregate retention" begin
    weights = fill(1/7,7)
    p = L.retention(weights,0.52,0.575)
    @test issorted(p) && p[end] > p[1]
    @test dot(p,weights) ≈ 0.52
    @test L.retention(weights,0.5,0.) == fill(0.5,7)
    @test L.cohorts(train,0.575) == L.cohorts(rows,0.575)[1:length(train)]
    m = L.Market(zeros(Int,700),1,7)
    L.set_initial_spells!(m,weights,8)
    @test count(==(7),m.spell)==100
    @test mean(L.exit_rates(m.spell,0.25,0.23,0.575)) ≈ 0.48
    @test L.month!(m,[0],rule; slope=0.575).filled == 0
end
