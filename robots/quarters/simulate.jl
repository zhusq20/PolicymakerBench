# Read one or two forecasts of quarterly sales rate and sales per employee.
include(joinpath(@__DIR__, "..", "adjustment", "Staffing.jl"))
import .Staffing as S

function simulate(input, output)
    println(output,"run,staff,production,hires,quits,releases,missed")
    for line in eachline(input)
        z = split(line, ',')
        id, initial, horizon, up, down = parse.(Int,z[1:5])
        separation,speed,band = parse.(Float64,z[6:8])
        policy = S.Policy(wait_up=up,wait_down=down,separation=separation,speed=speed)
        state = S.Payroll(initial)
        h=q=r=0
        sales=missed=orders=0.
        for k in 1:horizon
            demand,capacity = parse.(Float64,z[7+2k:8+2k])
            sales = 0.
            for month in 1:3
                a = S.step!(state,demand,capacity,band,policy)
                h += a.hires
                q += a.quits
                r += a.cuts
                sales += a.produced / 3
                missed += a.unfilled
                orders += demand
            end
        end
        @assert state.regular == initial+h-q-r
        println(output,join((id,state.regular,sales,h,q,r,missed/orders),","))
    end
end
open(ARGS[1]) do input
    open(ARGS[2],"w") do output
        simulate(input,output)
    end
end
