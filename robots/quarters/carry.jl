# Fixed one-quarter targets. Only the signed pressure counter crosses a boundary.
include(joinpath(@__DIR__, "..", "adjustment", "Staffing.jl"))
import .Staffing as S

function replay(input,output)
    header = split(readline(input),',')
    up,down=parse.(Int,header[1:2])
    rate,speed,band=parse.(Float64,header[3:5])
    policy=S.Policy(wait_up=up,wait_down=down,separation=rate,speed=speed)
    last = Dict{String,Int}()
    println(output,"firm,target,mode,pressure_in,pressure_out,staff,hires,quits,releases,production")
    for line in eachline(input)
        firm,t,n_str,goal_str,demand_str,capacity_str=split(line,',')
        n,goal=parse(Int,n_str),parse(Int,goal_str)
        demand=parse(Float64,demand_str)
        capacity=parse(Float64,capacity_str)
        @assert S.target(demand,capacity)==goal
        for mode in ("reset","carry")
            state=S.Payroll(n)
            prior=mode=="reset" ? 0 : get(last,firm,0)
            state.pressure=prior
            hires=quits=releases=0
            production=0.
            for _ in 1:3
                r=S.step!(state,demand,capacity,band,policy)
                hires+=r.hires
                quits+=r.quits
                releases+=r.cuts
                production+=r.produced/3
            end
            if mode=="carry"
                last[firm]=state.pressure
            end
            @assert n+hires-quits-releases==state.regular
            println(output,join((firm,t,mode,prior,state.pressure,state.regular,hires,quits,releases,production),","))
        end
    end
end
open(ARGS[1]) do input
    open(ARGS[2],"w") do output
        replay(input,output)
    end
end
