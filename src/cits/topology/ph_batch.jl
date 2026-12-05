# Batch driver around the UNMODIFIED upstream implementation
# third_party/Co-occurrence-reasoning-topology/cooccurrence_ph.jl (Kershaw, MIT licence).
#
# Protocol (stdin -> stdout, one job per line, standard library only):
#   input : <job_id>\t<set_1>|<set_2>|...|<set_m>
#           each <set_i> is a comma-separated list of positive integer vertex ids, possibly empty.
#   output: <job_id>\t<m>\t<seconds>\t<b1>:<d1> <b2>:<d2> ...
#           the H1 intervals reported by `cooccurrence_persistence(sets; maxdim=1)`;
#           d = -1 marks an essential class (never dies). Steps are numbered from 1.
#           Zero-length intervals are omitted by upstream.
# A final line "DONE\t<n_jobs>" is written when input is exhausted.

const UPSTREAM = get(ENV, "CITS_UPSTREAM_JL",
    joinpath(@__DIR__, "..", "..", "..", "third_party", "Co-occurrence-reasoning-topology", "cooccurrence_ph.jl"))
include(UPSTREAM)
using .CooccurrencePH

function parse_sets(field::AbstractString)
    sets = Vector{Vector{Int}}()
    for part in split(field, '|'; keepempty=true)
        if isempty(part)
            push!(sets, Int[])
        else
            push!(sets, [parse(Int, x) for x in split(part, ',')])
        end
    end
    sets
end

function main()
    # Warm-up so that compilation time is not attributed to the first job.
    cooccurrence_persistence([[1, 2], [2, 3], [1, 3], [1, 2, 3]]; maxdim=1)
    n = 0
    for line in eachline(stdin)
        isempty(strip(line)) && continue
        tab = findfirst('\t', line)
        tab === nothing && error("malformed input line (no tab)")
        job = line[1:prevind(line, tab)]
        sets = parse_sets(line[nextind(line, tab):end])
        t0 = time_ns()
        dgm = cooccurrence_persistence(sets; maxdim=1)
        dt = (time_ns() - t0) / 1e9
        h1 = join(("$(b):$(d)" for (dim, b, d) in dgm if dim == 1), " ")
        println(stdout, job, '\t', length(sets), '\t', dt, '\t', h1)
        n += 1
    end
    println(stdout, "DONE\t", n)
    flush(stdout)
end

main()
