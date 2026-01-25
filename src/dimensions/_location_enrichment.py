"""Helper functions for enriching data with location information.

When Location column is missing from part_receipts, we can enrich it
from sales_backorders using PONumber.
"""

import logging

import polars as pl

LOGGER = logging.getLogger(__name__)


def enrich_part_receipts_with_location(
    part_receipts_df: pl.DataFrame, sales_backorders_df: pl.DataFrame | None = None
) -> pl.DataFrame:
    """Enrich part_receipts with Location information.
    
    If Location column is missing, try to get it from sales_backorders
    by matching PONumber. If still missing, use "UNKNOWN" as fallback.
    
    Args:
        part_receipts_df: DataFrame from part_receipts.
        sales_backorders_df: Optional DataFrame from sales_backorders to enrich location.
        
    Returns:
        DataFrame with Location column (enriched or original).
    """
    if "Location" in part_receipts_df.columns:
        # Check if Location has meaningful values
        non_null_locations = part_receipts_df.filter(pl.col("Location").is_not_null())
        if len(non_null_locations) > 0:
            # Location column exists and has values, return as-is
            return part_receipts_df
    
    # Location column missing or all null - try to enrich from sales_backorders
    if sales_backorders_df is not None and "PurchaseOrderDetails" in sales_backorders_df.columns:
        LOGGER.info("Enriching part_receipts with location from sales_backorders")
        
        # Extract PONumber-Location mappings from PurchaseOrderDetails
        location_mappings = []
        for row in sales_backorders_df.iter_rows(named=True):
            part_number = row.get("PartNumber")
            location = row.get("Location")
            po_details = row.get("PurchaseOrderDetails", [])
            
            if not po_details:
                continue
            
            for po in po_details:
                if not isinstance(po, dict):
                    continue
                po_number = po.get("PONumber")
                po_location = po.get("Location")
                
                if po_number and po_location:
                    location_mappings.append({
                        "PONumber": po_number,
                        "PartNumber": part_number,
                        "Location": po_location,
                    })
        
        if location_mappings:
            location_df = pl.DataFrame(location_mappings)
            # Get most common location for each PONumber-PartNumber combination
            location_lookup = (
                location_df.group_by(["PONumber", "PartNumber"])
                .agg(pl.col("Location").mode().first().alias("Location"))
            )
            
            # Join with part_receipts
            enriched = part_receipts_df.join(
                location_lookup,
                on=["PONumber", "PartNumber"],
                how="left",
            )
            
            # Fill remaining nulls with "UNKNOWN"
            enriched = enriched.with_columns([
                pl.col("Location").fill_null("UNKNOWN")
            ])
            
            LOGGER.info(
                "Enriched %d records with location from sales_backorders, "
                "%d remain as UNKNOWN",
                len(enriched.filter(pl.col("Location") != "UNKNOWN")),
                len(enriched.filter(pl.col("Location") == "UNKNOWN")),
            )
            
            return enriched
    
    # No enrichment possible - use UNKNOWN
    LOGGER.warning(
        "Location column not found in part_receipts and cannot be enriched. "
        "Using 'UNKNOWN' for all records."
    )
    return part_receipts_df.with_columns([pl.lit("UNKNOWN").alias("Location")])
