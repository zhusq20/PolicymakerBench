using Test
include("run.jl")
spec = L.career_rule()
@testset "occupation draws and pay bins" begin
    @test L.pay_band.([599.,600.,900.,1400.]) == 1:4
    @test L.gap_band.([1,2,3,5,6,10]) == [1,1,2,2,3,3]
    @test all(spec.pay[7,:,:,:,:] .<= .6)
    @test all(.6 .< spec.pay[8,:,:,:,:] .<= .8)
    @test all(.8 .< spec.pay[9,:,:,:,:] .< 1.)
    @test all(spec.pay[10:12,:,:,:,:] .>= 1.)
    @test spec.transition[:,1,1,2] != spec.transition[:,1,1,5]
end

@testset "quarter boundary and accounting" begin
    data = load_us(ARGS[1])
    Random.seed!(71)
    b = B.Model(data["parameters"],data["initial_conditions"])
    c = L.Careers(b,spec,12)
    m = L.Economy(b,L.fit(L.panel()[1:169]),41;careers=c)
    # One available job. Only that occupation can be filled, whatever the prior.
    h = findfirst(>(0),m.market.job)
    o = c.occ[h]
    c.gap[h] = 1
    c.queue[1] = [mod1(o+1,22)]
    @test L.select_slot!(c,h,[1]) == (1,1)
    @test c.queue[1][1] != o
    empty!(c.queue[1])
    c.gap[h] = 0
    original = deepcopy(m)
    # One quarter including a displacement and rehire. Reconcile benefit
    # base and the actual wage paid by each employer separately.
    m.history .= -1
    m.history[h,:] .= [1,0,2]
    c.previous_occ[h,:] .= o
    c.occ[h] = mod1(o+1,22)
    c.monthly_gap[h,3] = 1
    m.market.month = 3
    m.firms.w_i[1] = 900.
    m.firms.N_i .= 0.
    m.firms.N_i[1:2] .= 1/3
    B.update_workers_wages!(m)
    e = only(c.events)
    @test e.origin==o && e.dest==c.occ[h] && e.months==1 && e.old==900.
    @test m.gross[h] ≈ (900+e.new)/3
    @test m.insured[h] ≈ 300.
    @test m.firms.w_i[2] ≈ e.new
    m.history[h,:] .= 2
    c.monthly_gap[h,:] .= 0
    m.firms.N_i[1:2] .= [0.,1.]
    B.update_workers_wages!(m)
    @test m.gross[h] ≈ e.new && length(c.events)==1
    m = original
    for q in 1:4
        B.run!(m,1)
        @test check_accounts(m)<1e-8
        @test length.(m.careers.queue) == length.(m.market.openings)
        @test all(i->m.market.job[i]<=0 || m.careers.gap[i]==0,eachindex(m.market.job))
    end
    @test !isempty(m.careers.events)
end
