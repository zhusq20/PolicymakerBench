include("Staffing.jl")
using Test
import .Staffing as S
@testset "hours and hiring" begin
    s=S.Payroll(100)
    p=S.Policy(separation=0.)
    a=S.step!(s,1.05,.01,.1,p)
    @test a.staff==100 && a.hours≈1.05 && a.produced≈1.05
    b=S.step!(s,.93,.01,.1,p)
    @test b.staff==100 && b.hours≈.93
    m=[S.step!(s,1.3,.01,.1,p) for _ in 1:3]
    @test [a.staff for a in m]==[100,100,110]
    @test m[1].produced≈1.15 && m[1].unfilled≈.15
    @test S.step!(s,1.,.01,.1,p).cuts==0
    @test S.step!(s,1.3,.01,.1,p).hires==0
end
@testset "temporary vs persistent slack" begin
    s=S.Payroll(100)
    p=S.Policy()
    a=S.step!(s,.7,.01,.03,p)
    @test (a.quits,a.hires,a.cuts,a.staff)==(1,0,0,99)
    m=[S.step!(s,.7,.01,.03,p) for _ in 1:3]
    @test m[2].cuts==0 && m[3].cuts>0
    quiet=S.Payroll(100)
    @test all(S.step!(quiet,.7,.01,.03,S.rule(:no_releases)).cuts==0 for _ in 1:12)
    @test 85<=quiet.regular<100
    @test S.step!(S.Payroll(100),.7,.01,.03,S.rule(:refill)).hires==1
    @test S.step!(S.Payroll(100),1.1,.01,.15,S.rule(:no_flex)).produced==1.
end
@testset "commissioning, price and conservation" begin
    inputs=((1.,.0125,1.,.01),(1.,.0125,1.,.01))
    for (m,want) in [(1,0),(6,0),(7,2),(9,2),(10,0)]
        q,a,t=S.operating(:delay,inputs[1]...,m,true,100)
        @test t==want && a==(m<=6 ? .01 : .0125)
    end
    function result(mode)
        S.runpath(100,2,.02,true,true,mode,S.rule(mode),inputs)
    end
    @test result(:delay)[8:9]==(2.,2.)
    @test result(:instant)[2]==80.
    @test result(:price_low)[2]<100<result(:price_high)[2]
    for mode in S.variants
        path=result(mode)
        @test 100+path[5]-path[6]-path[7]+path[8]-path[9]==path[13]
        @test path[2]==path[13] && 0<=path[12]<=1
    end
end
