# Backtest research results

Generated 2026-12-06 by `python -m optrade research`. Period: 2012-01-01 to today.
Rules: 45 DTE entries weekly, max 3 open, 2% of a $25k account risked per trade,
50% take-profit, 2x-credit stop (debit: 50% stop), 21-DTE exit.

> How to read this: these are simulated prices (Black-Scholes using real
> historical volatility-index IV for SPY/QQQ/GLD), not real fills. Use it to
> compare rules against each other, not as a P&L promise. Low CAGR is expected:
> only ~6% of the account is at risk at any time.

## Top 10 by Sharpe (30+ trades)

| ticker   | strategy         | filter          | iv_source   |   trades |   win_rate |   expectancy |   profit_factor |   cagr |   max_drawdown |   sharpe |
|:---------|:-----------------|:----------------|:------------|---------:|-----------:|-------------:|----------------:|-------:|---------------:|---------:|
| GLD      | Cash-Secured Put | IV rank >= 30   | ^GVZ        |      296 |      0.824 |       32.310 |           1.790 |  0.022 |         -0.112 |    0.580 |
| QQQ      | Bull Call Spread | always          | ^VXN        |      600 |      0.593 |       44.390 |           1.320 |  0.050 |         -0.230 |    0.570 |
| SPY      | Bull Call Spread | always          | ^VIX        |      590 |      0.585 |       37.090 |           1.330 |  0.043 |         -0.208 |    0.550 |
| QQQ      | Bull Call Spread | IV rank < 30    | ^VXN        |      396 |      0.591 |       37.090 |           1.360 |  0.032 |         -0.168 |    0.490 |
| SPY      | Cash-Secured Put | IV rank >= 30   | ^VIX        |      102 |      0.912 |       62.760 |           1.770 |  0.015 |         -0.128 |    0.460 |
| SPY      | Cash-Secured Put | always          | ^VIX        |      504 |      0.825 |       29.230 |           1.380 |  0.032 |         -0.129 |    0.450 |
| GLD      | Cash-Secured Put | playbook regime | ^GVZ        |       86 |      0.837 |       37.490 |           1.990 |  0.008 |         -0.046 |    0.440 |
| SPY      | Bull Call Spread | IV rank < 30    | ^VIX        |      472 |      0.574 |       26.510 |           1.270 |  0.028 |         -0.167 |    0.430 |
| QQQ      | Cash-Secured Put | always          | ^VXN        |      598 |      0.818 |       26.690 |           1.330 |  0.034 |         -0.193 |    0.420 |
| QQQ      | Cash-Secured Put | IV rank >= 30   | ^VXN        |      199 |      0.854 |       42.400 |           1.510 |  0.020 |         -0.105 |    0.370 |

## Walk-forward: SPY bull put spread parameters

In-sample 2010-2018, out-of-sample 2019-today. Trust rules that work in BOTH.

|   short_delta |   take_profit |   exit_dte |   is_trades |   is_win_rate |   is_expectancy |   is_profit_factor |   is_cagr |   is_max_drawdown |   is_sharpe |   oos_trades |   oos_win_rate |   oos_expectancy |   oos_profit_factor |   oos_cagr |   oos_max_drawdown |   oos_sharpe |
|--------------:|--------------:|-----------:|------------:|--------------:|----------------:|-------------------:|----------:|------------------:|------------:|-------------:|---------------:|-----------------:|--------------------:|-----------:|-------------------:|-------------:|
|         0.300 |         0.500 |      0.000 |     352.000 |         0.827 |           4.790 |              1.120 |     0.007 |            -0.113 |       0.170 |      324.000 |          0.843 |           20.250 |               1.370 |      0.030 |             -0.112 |        0.490 |
|         0.300 |         1.000 |      0.000 |     211.000 |         0.787 |          35.280 |              1.660 |     0.029 |            -0.068 |       0.680 |      190.000 |          0.753 |           22.050 |               1.260 |      0.020 |             -0.160 |        0.350 |
|         0.300 |         0.750 |      0.000 |     297.000 |         0.788 |          14.350 |              1.270 |     0.018 |            -0.097 |       0.340 |      270.000 |          0.781 |           13.630 |               1.180 |      0.018 |             -0.157 |        0.280 |
|         0.250 |         0.750 |      0.000 |     313.000 |         0.789 |           5.550 |              1.130 |     0.007 |            -0.070 |       0.190 |      292.000 |          0.784 |            9.270 |               1.150 |      0.013 |             -0.115 |        0.250 |
|         0.250 |         1.000 |      0.000 |     216.000 |         0.778 |          20.690 |              1.440 |     0.018 |            -0.059 |       0.500 |      195.000 |          0.754 |           11.940 |               1.170 |      0.011 |             -0.100 |        0.250 |
|         0.160 |         1.000 |      0.000 |     222.000 |         0.766 |           5.030 |              1.190 |     0.005 |            -0.047 |       0.250 |      195.000 |          0.759 |            5.080 |               1.120 |      0.005 |             -0.049 |        0.170 |
|         0.250 |         0.500 |      0.000 |     374.000 |         0.837 |           6.440 |              1.220 |     0.010 |            -0.070 |       0.290 |      347.000 |          0.810 |            3.100 |               1.060 |      0.005 |             -0.122 |        0.130 |
|         0.300 |         0.500 |     21.000 |     397.000 |         0.746 |           7.190 |              1.210 |     0.012 |            -0.095 |       0.280 |      356.000 |          0.736 |            1.470 |               1.030 |      0.003 |             -0.139 |        0.080 |
|         0.300 |         0.750 |     21.000 |     366.000 |         0.713 |          10.210 |              1.270 |     0.015 |            -0.082 |       0.350 |      328.000 |          0.695 |            0.970 |               1.020 |      0.002 |             -0.143 |        0.060 |
|         0.300 |         1.000 |     21.000 |     349.000 |         0.708 |           6.810 |              1.170 |     0.010 |            -0.088 |       0.230 |      311.000 |          0.685 |           -2.580 |               0.960 |     -0.004 |             -0.160 |       -0.040 |
|         0.250 |         0.750 |     21.000 |     373.000 |         0.737 |           3.270 |              1.100 |     0.005 |            -0.065 |       0.160 |      333.000 |          0.703 |           -2.420 |               0.960 |     -0.004 |             -0.154 |       -0.050 |
|         0.160 |         0.750 |      0.000 |     356.000 |         0.753 |          -1.770 |              0.930 |    -0.003 |            -0.065 |      -0.090 |      323.000 |          0.749 |           -1.810 |               0.950 |     -0.003 |             -0.108 |       -0.060 |
|         0.250 |         0.500 |     21.000 |     410.000 |         0.763 |           2.330 |              1.090 |     0.004 |            -0.069 |       0.140 |      367.000 |          0.749 |           -3.460 |               0.930 |     -0.007 |             -0.168 |       -0.100 |
|         0.250 |         1.000 |     21.000 |     352.000 |         0.727 |           1.380 |              1.040 |     0.002 |            -0.075 |       0.080 |      312.000 |          0.686 |           -6.970 |               0.880 |     -0.011 |             -0.176 |       -0.180 |
|         0.160 |         0.500 |      0.000 |     413.000 |         0.787 |          -2.620 |              0.880 |    -0.005 |            -0.056 |      -0.190 |      367.000 |          0.785 |           -4.610 |               0.850 |     -0.009 |             -0.127 |       -0.240 |
|         0.160 |         0.750 |     21.000 |     391.000 |         0.714 |          -3.620 |              0.850 |    -0.006 |            -0.077 |      -0.250 |      346.000 |          0.699 |           -5.570 |               0.840 |     -0.010 |             -0.128 |       -0.270 |
|         0.160 |         1.000 |     21.000 |     359.000 |         0.713 |          -4.170 |              0.830 |    -0.007 |            -0.071 |      -0.270 |      316.000 |          0.677 |           -6.800 |               0.820 |     -0.011 |             -0.138 |       -0.310 |
|         0.160 |         0.500 |     21.000 |     429.000 |         0.744 |          -3.740 |              0.820 |    -0.007 |            -0.074 |      -0.320 |      380.000 |          0.753 |           -6.080 |               0.810 |     -0.012 |             -0.149 |       -0.350 |

## Full matrix

| ticker   | strategy         | filter          | iv_source   |   trades |   win_rate |   expectancy |   profit_factor |   cagr |   max_drawdown |   sharpe |
|:---------|:-----------------|:----------------|:------------|---------:|-----------:|-------------:|----------------:|-------:|---------------:|---------:|
| SPY      | Bull Put Spread  | always          | ^VIX        |      685 |      0.761 |        2.140 |           1.050 |  0.004 |         -0.160 |    0.110 |
| SPY      | Bull Put Spread  | playbook regime | ^VIX        |       78 |      0.795 |       -0.220 |           0.990 | -0.000 |         -0.064 |    0.000 |
| SPY      | Bull Put Spread  | IV rank >= 30   | ^VIX        |      168 |      0.821 |        6.620 |           1.160 |  0.003 |         -0.054 |    0.160 |
| SPY      | Bull Put Spread  | IV rank < 30    | ^VIX        |      528 |      0.739 |        0.360 |           1.010 |  0.001 |         -0.128 |    0.030 |
| SPY      | Cash-Secured Put | always          | ^VIX        |      504 |      0.825 |       29.230 |           1.380 |  0.032 |         -0.129 |    0.450 |
| SPY      | Cash-Secured Put | playbook regime | ^VIX        |        3 |      0.667 |     -408.930 |           0.120 | -0.003 |         -0.056 |   -0.270 |
| SPY      | Cash-Secured Put | IV rank >= 30   | ^VIX        |      102 |      0.912 |       62.760 |           1.770 |  0.015 |         -0.128 |    0.460 |
| SPY      | Cash-Secured Put | IV rank < 30    | ^VIX        |      257 |      0.778 |       -3.100 |           0.940 | -0.002 |         -0.190 |   -0.030 |
| SPY      | Iron Condor      | always          | ^VIX        |      576 |      0.545 |      -13.810 |           0.650 | -0.025 |         -0.383 |   -0.560 |
| SPY      | Iron Condor      | playbook regime | ^VIX        |       29 |      0.552 |       -5.860 |           0.850 | -0.001 |         -0.035 |   -0.060 |
| SPY      | Iron Condor      | IV rank >= 30   | ^VIX        |      152 |      0.539 |      -20.030 |           0.640 | -0.009 |         -0.199 |   -0.320 |
| SPY      | Iron Condor      | IV rank < 30    | ^VIX        |      465 |      0.574 |      -11.330 |           0.680 | -0.016 |         -0.242 |   -0.420 |
| SPY      | Bear Call Spread | always          | ^VIX        |      608 |      0.503 |      -20.730 |           0.440 | -0.046 |         -0.509 |   -1.410 |
| SPY      | Bear Call Spread | playbook regime | ^VIX        |      119 |      0.496 |      -36.470 |           0.380 | -0.013 |         -0.182 |   -0.820 |
| SPY      | Bear Call Spread | IV rank >= 30   | ^VIX        |      162 |      0.519 |      -31.100 |           0.420 | -0.015 |         -0.209 |   -0.860 |
| SPY      | Bear Call Spread | IV rank < 30    | ^VIX        |      473 |      0.524 |      -17.330 |           0.500 | -0.026 |         -0.339 |   -0.980 |
| SPY      | Bull Call Spread | always          | ^VIX        |      590 |      0.585 |       37.090 |           1.330 |  0.043 |         -0.208 |    0.550 |
| SPY      | Bull Call Spread | playbook regime | ^VIX        |      431 |      0.561 |       14.740 |           1.170 |  0.015 |         -0.155 |    0.270 |
| SPY      | Bull Call Spread | IV rank >= 30   | ^VIX        |      152 |      0.638 |       32.510 |           1.370 |  0.012 |         -0.130 |    0.320 |
| SPY      | Bull Call Spread | IV rank < 30    | ^VIX        |      472 |      0.574 |       26.510 |           1.270 |  0.028 |         -0.167 |    0.430 |
| SPY      | Bear Put Spread  | always          | ^VIX        |      297 |      0.269 |      -62.880 |           0.250 | -0.088 |         -0.748 |   -1.670 |
| SPY      | Bear Put Spread  | playbook regime | ^VIX        |       96 |      0.156 |     -124.800 |           0.120 | -0.043 |         -0.496 |   -1.600 |
| SPY      | Bear Put Spread  | IV rank >= 30   | ^VIX        |      134 |      0.119 |     -123.580 |           0.060 | -0.070 |         -0.667 |   -2.110 |
| SPY      | Bear Put Spread  | IV rank < 30    | ^VIX        |      290 |      0.283 |      -61.930 |           0.330 | -0.081 |         -0.718 |   -1.460 |
| QQQ      | Bull Put Spread  | always          | ^VXN        |      681 |      0.684 |      -14.140 |           0.660 | -0.032 |         -0.395 |   -0.730 |
| QQQ      | Bull Put Spread  | playbook regime | ^VXN        |      172 |      0.686 |      -19.880 |           0.630 | -0.010 |         -0.156 |   -0.440 |
| QQQ      | Bull Put Spread  | IV rank >= 30   | ^VXN        |      277 |      0.708 |      -16.120 |           0.700 | -0.013 |         -0.241 |   -0.450 |
| QQQ      | Bull Put Spread  | IV rank < 30    | ^VXN        |      425 |      0.689 |      -11.060 |           0.720 | -0.014 |         -0.201 |   -0.400 |
| QQQ      | Cash-Secured Put | always          | ^VXN        |      598 |      0.818 |       26.690 |           1.330 |  0.034 |         -0.193 |    0.420 |
| QQQ      | Cash-Secured Put | playbook regime | ^VXN        |       11 |      0.818 |      -65.450 |           0.420 | -0.002 |         -0.050 |   -0.180 |
| QQQ      | Cash-Secured Put | IV rank >= 30   | ^VXN        |      199 |      0.854 |       42.400 |           1.510 |  0.020 |         -0.105 |    0.370 |
| QQQ      | Cash-Secured Put | IV rank < 30    | ^VXN        |      298 |      0.799 |       17.640 |           1.400 |  0.013 |         -0.127 |    0.340 |
| QQQ      | Iron Condor      | always          | ^VXN        |      523 |      0.291 |      -40.110 |           0.140 | -0.115 |         -0.839 |   -2.580 |
| QQQ      | Iron Condor      | playbook regime | ^VXN        |       50 |      0.460 |      -28.100 |           0.470 | -0.004 |         -0.074 |   -0.360 |
| QQQ      | Iron Condor      | IV rank >= 30   | ^VXN        |      249 |      0.430 |      -51.060 |           0.270 | -0.046 |         -0.512 |   -1.350 |
| QQQ      | Iron Condor      | IV rank < 30    | ^VXN        |      385 |      0.286 |      -44.740 |           0.120 | -0.075 |         -0.689 |   -2.090 |
| QQQ      | Bear Call Spread | always          | ^VXN        |      629 |      0.370 |      -31.620 |           0.230 | -0.101 |         -0.795 |   -2.690 |
| QQQ      | Bear Call Spread | playbook regime | ^VXN        |      129 |      0.519 |      -41.210 |           0.360 | -0.016 |         -0.223 |   -0.940 |
| QQQ      | Bear Call Spread | IV rank >= 30   | ^VXN        |      271 |      0.491 |      -35.430 |           0.330 | -0.032 |         -0.389 |   -1.330 |
| QQQ      | Bear Call Spread | IV rank < 30    | ^VXN        |      397 |      0.413 |      -34.650 |           0.250 | -0.052 |         -0.555 |   -1.800 |
| QQQ      | Bull Call Spread | always          | ^VXN        |      600 |      0.593 |       44.390 |           1.320 |  0.050 |         -0.230 |    0.570 |
| QQQ      | Bull Call Spread | playbook regime | ^VXN        |      423 |      0.570 |       19.300 |           1.180 |  0.019 |         -0.177 |    0.300 |
| QQQ      | Bull Call Spread | IV rank >= 30   | ^VXN        |      247 |      0.555 |        1.320 |           1.010 | -0.000 |         -0.334 |    0.030 |
| QQQ      | Bull Call Spread | IV rank < 30    | ^VXN        |      396 |      0.591 |       37.090 |           1.360 |  0.032 |         -0.168 |    0.490 |
| QQQ      | Bear Put Spread  | always          | ^VXN        |      296 |      0.314 |      -63.500 |           0.270 | -0.089 |         -0.752 |   -1.550 |
| QQQ      | Bear Put Spread  | playbook regime | ^VXN        |       67 |      0.224 |     -152.320 |           0.170 | -0.035 |         -0.425 |   -1.430 |
| QQQ      | Bear Put Spread  | IV rank >= 30   | ^VXN        |      165 |      0.212 |     -104.120 |           0.150 | -0.075 |         -0.690 |   -1.810 |
| QQQ      | Bear Put Spread  | IV rank < 30    | ^VXN        |      257 |      0.288 |      -68.750 |           0.290 | -0.079 |         -0.709 |   -1.550 |
| GLD      | Bull Put Spread  | always          | ^GVZ        |      534 |      0.637 |      -11.490 |           0.640 | -0.019 |         -0.280 |   -0.630 |
| GLD      | Bull Put Spread  | playbook regime | ^GVZ        |      204 |      0.691 |       -3.640 |           0.880 | -0.002 |         -0.070 |   -0.100 |
| GLD      | Bull Put Spread  | IV rank >= 30   | ^GVZ        |      318 |      0.664 |       -6.560 |           0.790 | -0.006 |         -0.133 |   -0.230 |
| GLD      | Bull Put Spread  | IV rank < 30    | ^GVZ        |      344 |      0.631 |      -14.880 |           0.590 | -0.015 |         -0.217 |   -0.660 |
| GLD      | Cash-Secured Put | always          | ^GVZ        |      619 |      0.771 |        5.200 |           1.100 |  0.008 |         -0.255 |    0.170 |
| GLD      | Cash-Secured Put | playbook regime | ^GVZ        |       86 |      0.837 |       37.490 |           1.990 |  0.008 |         -0.046 |    0.440 |
| GLD      | Cash-Secured Put | IV rank >= 30   | ^GVZ        |      296 |      0.824 |       32.310 |           1.790 |  0.022 |         -0.112 |    0.580 |
| GLD      | Cash-Secured Put | IV rank < 30    | ^GVZ        |      349 |      0.736 |      -10.010 |           0.820 | -0.010 |         -0.237 |   -0.220 |
| GLD      | Iron Condor      | always          | ^GVZ        |      483 |      0.542 |      -21.850 |           0.520 | -0.036 |         -0.433 |   -0.850 |
| GLD      | Iron Condor      | playbook regime | ^GVZ        |       49 |      0.551 |      -19.170 |           0.610 | -0.003 |         -0.058 |   -0.250 |
| GLD      | Iron Condor      | IV rank >= 30   | ^GVZ        |      291 |      0.574 |      -22.290 |           0.600 | -0.020 |         -0.274 |   -0.530 |
| GLD      | Iron Condor      | IV rank < 30    | ^GVZ        |      301 |      0.502 |      -34.670 |           0.380 | -0.036 |         -0.426 |   -1.130 |
| GLD      | Bear Call Spread | always          | ^GVZ        |      550 |      0.680 |      -11.400 |           0.670 | -0.019 |         -0.259 |   -0.590 |
| GLD      | Bear Call Spread | playbook regime | ^GVZ        |      136 |      0.691 |      -12.900 |           0.690 | -0.005 |         -0.092 |   -0.310 |
| GLD      | Bear Call Spread | IV rank >= 30   | ^GVZ        |      300 |      0.663 |      -17.310 |           0.610 | -0.015 |         -0.224 |   -0.570 |
| GLD      | Bear Call Spread | IV rank < 30    | ^GVZ        |      339 |      0.646 |      -16.600 |           0.570 | -0.017 |         -0.236 |   -0.700 |
| GLD      | Bull Call Spread | always          | ^GVZ        |      482 |      0.421 |      -30.430 |           0.580 | -0.058 |         -0.623 |   -0.770 |
| GLD      | Bull Call Spread | playbook regime | ^GVZ        |      194 |      0.515 |       10.040 |           1.100 |  0.005 |         -0.179 |    0.130 |
| GLD      | Bull Call Spread | IV rank >= 30   | ^GVZ        |      212 |      0.429 |      -34.000 |           0.630 | -0.022 |         -0.322 |   -0.420 |
| GLD      | Bull Call Spread | IV rank < 30    | ^GVZ        |      301 |      0.432 |      -24.100 |           0.740 | -0.023 |         -0.401 |   -0.330 |
| GLD      | Bear Put Spread  | always          | ^GVZ        |      486 |      0.479 |      -17.300 |           0.830 | -0.027 |         -0.399 |   -0.310 |
| GLD      | Bear Put Spread  | playbook regime | ^GVZ        |      211 |      0.460 |      -16.830 |           0.830 | -0.010 |         -0.225 |   -0.210 |
| GLD      | Bear Put Spread  | IV rank >= 30   | ^GVZ        |      218 |      0.468 |      -22.330 |           0.770 | -0.014 |         -0.219 |   -0.270 |
| GLD      | Bear Put Spread  | IV rank < 30    | ^GVZ        |      308 |      0.474 |      -15.470 |           0.860 | -0.014 |         -0.287 |   -0.210 |
