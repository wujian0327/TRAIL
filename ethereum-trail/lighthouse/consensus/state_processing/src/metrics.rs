pub use metrics::*;
use std::sync::LazyLock;

/*
 * Participation Metrics
 */
pub static PARTICIPATION_PREV_EPOCH_HEAD_ATTESTING_GWEI_TOTAL: LazyLock<Result<IntGauge>> =
    LazyLock::new(|| {
        try_create_int_gauge(
            "beacon_participation_prev_epoch_head_attesting_gwei_total",
            "Total effective balance (gwei) of validators who attested to the head in the previous epoch",
        )
    });
pub static PARTICIPATION_PREV_EPOCH_TARGET_ATTESTING_GWEI_TOTAL: LazyLock<Result<IntGauge>> =
    LazyLock::new(|| {
        try_create_int_gauge(
            "beacon_participation_prev_epoch_target_attesting_gwei_total",
            "Total effective balance (gwei) of validators who attested to the target in the previous epoch",
        )
    });
pub static PARTICIPATION_PREV_EPOCH_SOURCE_ATTESTING_GWEI_TOTAL: LazyLock<Result<IntGauge>> =
    LazyLock::new(|| {
        try_create_int_gauge(
            "beacon_participation_prev_epoch_source_attesting_gwei_total",
            "Total effective balance (gwei) of validators who attested to the source in the previous epoch",
        )
    });
pub static PARTICIPATION_CURRENT_EPOCH_TOTAL_ACTIVE_GWEI_TOTAL: LazyLock<Result<IntGauge>> =
    LazyLock::new(|| {
        try_create_int_gauge(
            "beacon_participation_current_epoch_active_gwei_total",
            "Total effective balance (gwei) of validators who are active in the current epoch",
        )
    });
/*
 * Processing metrics
 */
pub static PROCESS_EPOCH_TIME: LazyLock<Result<Histogram>> = LazyLock::new(|| {
    try_create_histogram(
        "beacon_state_processing_process_epoch",
        "Time required for process_epoch",
    )
});
pub static BUILD_EPOCH_CACHE_TIME: LazyLock<Result<Histogram>> = LazyLock::new(|| {
    try_create_histogram(
        "beacon_state_processing_epoch_cache",
        "Time required to build the epoch cache",
    )
});
pub static BUILD_PROGRESSIVE_BALANCES_CACHE_TIME: LazyLock<Result<Histogram>> =
    LazyLock::new(|| {
        try_create_histogram(
            "beacon_state_processing_progressive_balances_cache",
            "Time required to build the progressive balances cache",
        )
    });

/*
 * TRAIL devnet evidence metrics
 */
pub static TRAIL_EVIDENCE_PATHS_TOTAL: LazyLock<Result<IntCounterVec>> = LazyLock::new(|| {
    try_create_int_counter_vec(
        "trail_evidence_paths_total",
        "Total number of TRAIL path evidence records observed during block processing",
        &["outcome"],
    )
});

pub static TRAIL_EVIDENCE_SOURCES_TOTAL: LazyLock<Result<IntCounterVec>> =
    LazyLock::new(|| {
        try_create_int_counter_vec(
            "trail_evidence_sources_total",
            "Total number of valid TRAIL path evidence records by evidence source",
            &["source"],
        )
    });

pub static TRAIL_INLINE_EVIDENCE_VERIFY_SECONDS: LazyLock<Result<Histogram>> =
    LazyLock::new(|| {
        try_create_histogram(
            "trail_inline_evidence_verify_seconds",
            "Time required to validate one block's inline TRAIL evidence",
        )
    });

pub static TRAIL_PATH_BLS_VERIFY_SECONDS: LazyLock<Result<Histogram>> = LazyLock::new(|| {
    try_create_histogram_with_buckets(
        "trail_path_bls_verify_seconds",
        "BLS aggregate_verify time for one inline TRAIL path signature",
        exponential_buckets(0.0001, 1.12, 64),
    )
});

pub static TRAIL_BLOCK_BLS_VERIFY_SECONDS: LazyLock<Result<Histogram>> = LazyLock::new(|| {
    try_create_histogram_with_buckets(
        "trail_block_bls_verify_seconds",
        "Sum of BLS aggregate_verify times for one block's valid inline TRAIL paths",
        exponential_buckets(0.001, 1.12, 80),
    )
});

pub static TRAIL_EVIDENCE_EPOCH_VALID_PATHS: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_evidence_epoch_valid_paths",
            "Number of valid TRAIL path evidence records observed for an evidence epoch",
            &["epoch"],
        )
    });

pub static TRAIL_EVIDENCE_EPOCH_INVALID_PATHS: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_evidence_epoch_invalid_paths",
            "Number of invalid TRAIL path evidence records observed for an evidence epoch",
            &["epoch"],
        )
    });

pub static TRAIL_EVIDENCE_EPOCH_DUPLICATE_RECEIVERS: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_evidence_epoch_duplicate_receivers",
            "Number of duplicate TRAIL receiver proofs observed for an evidence epoch",
            &["epoch"],
        )
    });

pub static TRAIL_EVIDENCE_EPOCH_SCORED_VALIDATORS: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_evidence_epoch_scored_validators",
            "Number of validators with non-zero TRAIL evidence score for an evidence epoch",
            &["epoch"],
        )
    });

pub static TRAIL_EVIDENCE_EPOCH_MAX_SCORE_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_evidence_epoch_max_score_scaled",
            "Maximum scaled TRAIL evidence score observed for an evidence epoch",
            &["epoch"],
        )
    });

pub static TRAIL_EVIDENCE_EPOCH_BOUND_VIOLATION: LazyLock<Result<IntGaugeVec>> = LazyLock::new(
    || {
        try_create_int_gauge_vec(
            "trail_evidence_epoch_bound_violation",
            "Whether any TRAIL evidence score exceeds the configured bonus cap for an evidence epoch",
            &["epoch"],
        )
    },
);

pub static TRAIL_EPOCH_SCORE_SCALED: LazyLock<Result<IntGaugeVec>> = LazyLock::new(|| {
    try_create_int_gauge_vec(
        "trail_epoch_score_scaled",
        "Scaled TRAIL propagation score by evidence epoch and validator",
        &["evidence_epoch", "validator_index"],
    )
});

pub static TRAIL_EPOCH_RAW_CONTRIBUTION_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_epoch_raw_contribution_scaled",
            "Scaled raw TRAIL path contribution by evidence epoch and validator",
            &["evidence_epoch", "validator_index"],
        )
    });

pub static TRAIL_EPOCH_SATURATED_CONTRIBUTION_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_epoch_saturated_contribution_scaled",
            "Scaled saturated TRAIL contribution by evidence epoch and validator",
            &["evidence_epoch", "validator_index"],
        )
    });

pub static TRAIL_EPOCH_SCORE_TOTAL_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_epoch_score_total_scaled",
            "Total scaled TRAIL propagation score by evidence epoch",
            &["evidence_epoch"],
        )
    });

pub static TRAIL_EPOCH_SCORE_SHARE_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_epoch_score_share_scaled",
            "Scaled share of total TRAIL propagation score by evidence epoch and validator",
            &["evidence_epoch", "validator_index"],
        )
    });

pub static TRAIL_CREDIT_EPOCH_RECORDS: LazyLock<Result<IntGaugeVec>> = LazyLock::new(|| {
    try_create_int_gauge_vec(
        "trail_credit_epoch_records",
        "Number of TRAIL devnet credit ledger records by evidence epoch and settlement status",
        &["epoch", "status"],
    )
});

pub static TRAIL_CREDIT_EPOCH_TOTAL_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_credit_epoch_total_scaled",
            "Scaled TRAIL devnet credit ledger totals by evidence epoch and role",
            &["epoch", "role"],
        )
    });

pub static TRAIL_CREDIT_VALIDATOR_TOTAL_SCALED: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_credit_validator_total_scaled",
            "Scaled TRAIL devnet credit ledger totals by evidence epoch, role, and validator",
            &["epoch", "role", "validator_index"],
        )
    });

pub static TRAIL_CREDIT_EPOCH_CONSERVATION_VIOLATION: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_credit_epoch_conservation_violation",
            "Whether TRAIL devnet credit ledger accounting violates fee-budget conservation",
            &["epoch"],
        )
    });

pub static TRAIL_FEE_SETTLEMENT_RECORDS_TOTAL: LazyLock<Result<IntGaugeVec>> = LazyLock::new(
    || {
        try_create_int_gauge_vec(
            "trail_fee_settlement_records_total",
            "Number of TRAIL fee settlement records by evidence epoch, settlement state, and role",
            &["epoch", "state", "role"],
        )
    },
);

pub static TRAIL_FEE_SETTLEMENT_AMOUNT_WEI: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_fee_settlement_amount_wei",
            "TRAIL fee settlement amount by evidence epoch and role",
            &["epoch", "role"],
        )
    });

pub static TRAIL_FEE_VALIDATOR_AMOUNT_WEI: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_fee_validator_amount_wei",
            "TRAIL fee settlement amount by evidence epoch, validator, and role",
            &["epoch", "validator_index", "role"],
        )
    });

pub static TRAIL_FEE_BURNED_AMOUNT_WEI: LazyLock<Result<IntGaugeVec>> = LazyLock::new(|| {
    try_create_int_gauge_vec(
        "trail_fee_burned_amount_wei",
        "TRAIL burned fee settlement amount by evidence epoch",
        &["epoch"],
    )
});

pub static TRAIL_FEE_CONSERVATION_VIOLATION: LazyLock<Result<IntGaugeVec>> =
    LazyLock::new(|| {
        try_create_int_gauge_vec(
            "trail_fee_conservation_violation",
            "Whether TRAIL fee settlement accounting violates conservation",
            &["epoch"],
        )
    });

/*
 * Participation Metrics (progressive balances)
 */
pub static PARTICIPATION_PREV_EPOCH_TARGET_ATTESTING_GWEI_PROGRESSIVE_TOTAL: LazyLock<
    Result<IntGauge>,
> = LazyLock::new(|| {
    try_create_int_gauge(
        "beacon_participation_prev_epoch_target_attesting_gwei_progressive_total",
        "Progressive total effective balance (gwei) of validators who attested to the target in the previous epoch",
    )
});
pub static PARTICIPATION_CURR_EPOCH_TARGET_ATTESTING_GWEI_PROGRESSIVE_TOTAL: LazyLock<
    Result<IntGauge>,
> = LazyLock::new(|| {
    try_create_int_gauge(
        "beacon_participation_curr_epoch_target_attesting_gwei_progressive_total",
        "Progressive total effective balance (gwei) of validators who attested to the target in the current epoch",
    )
});
