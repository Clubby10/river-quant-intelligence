from test_features import run_q


def test_labels_coverage_and_chronological_boundaries(tmp_path):
    run_q(tmp_path, r'''
\l q/dataset.q

n:240;

rows:([]
    sym:n#`BTC;
    predictionTime:2026.11.30D12:00:00+0D00:00:01*til n;
    mid:n#100f;
    quoteFresh:n#1b;
    quoteCoverage:n#1b;
    featuresReady:n#1b;
    spreadBps:n#1f;
    bookImbalance:n#0f;
    momentum60sBps:n#1f;
    volatility60sBps:n#1f;
    volume60s:n#1f;
    tradeIntensity60s:n#1f
    );

labeled:.dataset.label[rows;1f];

assert[all `unchanged=230#labeled`label];
assert[not any 10#reverse labeled`labelReady];

splits:.dataset.split[
    labeled;
    2026.11.30D12:01:20;
    2026.11.30D12:02:40;
    2026.11.30D12:04:00];

assert[70 70 70~value count each splits];

assert[all (splits[`train]`labelEnd)<2026.11.30D12:01:20];
assert[all (splits[`validation]`labelEnd)<2026.11.30D12:02:40];

changed:update mid:110f from rows where i=10;
changed:update mid:90f from changed where i=11;

labeled:.dataset.label[changed;1f];

assert[`up`down~2#labeled`label];

gapped:update quoteCoverage:0b from rows where i=10;
labeled:.dataset.label[gapped;1f];

assert[not first labeled`labelReady];
''')