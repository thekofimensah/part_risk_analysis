"""Check current inventory for a part-location in Elasticsearch."""

import sys
from pathlib import Path

# Add project root to path
project_root = Path(__file__).parent.parent
sys.path.insert(0, str(project_root))

from src.config import ElasticsearchConfig
from src.elasticsearch_client import ElasticsearchClient


def main():
    """Check current inventory in Elasticsearch."""
    if len(sys.argv) < 3:
        print("Usage: python scripts/check_elasticsearch_inventory.py <part_number> <location>")
        print("Example: python scripts/check_elasticsearch_inventory.py WWU981984 L9")
        return 1
    
    part_number = sys.argv[1]
    location = sys.argv[2]
    
    print(f"Checking Elasticsearch for: {part_number} @ {location}")
    print("=" * 100)
    
    try:
        config = ElasticsearchConfig()
        client = ElasticsearchClient(config)
        
        # Query for this specific part
        query = {
            "query": {
                "bool": {
                    "must": [
                        {"term": {"PartNumber.keyword": part_number}},
                        {
                            "nested": {
                                "path": "LocationDetails",
                                "query": {
                                    "term": {"LocationDetails.Location.keyword": location}
                                }
                            }
                        }
                    ]
                }
            },
            "size": 10,
            "sort": [{"DateTimeUpdated": {"order": "desc"}}]
        }
        
        print("\nQuerying Elasticsearch...")
        # Use the client directly to get full response
        response = client.client.search(index="qoh_history", body=query)
        
        total = response["hits"]["total"]
        if isinstance(total, dict):
            total_value = total["value"]
        else:
            total_value = total
        
        if total_value == 0:
            print(f"\nNo records found for {part_number} @ {location}")
            return 0
        
        print(f"\nFound {total_value} record(s)")
        print("\nMost recent snapshot(s):")
        print("-" * 100)
        
        for hit in response["hits"]["hits"]:
            source = hit["_source"]
            print(f"\nDateTimeUpdated: {source.get('DateTimeUpdated')}")
            print(f"PartNumber: {source.get('PartNumber')}")
            print(f"Top-level QuantityAvailable: {source.get('QuantityAvailable')}")
            print(f"Top-level QuantityOnHand: {source.get('QuantityOnHand')}")
            
            # Find the specific location in LocationDetails
            location_details = source.get("LocationDetails", [])
            print(f"\nLocationDetails (found {len(location_details)} location(s)):")
            
            found_location = False
            for loc_detail in location_details:
                if loc_detail.get("Location") == location:
                    found_location = True
                    print(f"  ✓ Location: {loc_detail.get('Location')}")
                    print(f"    QuantityAvailable: {loc_detail.get('QuantityAvailable')}")
                    print(f"    QuantityOnHand: {loc_detail.get('QuantityOnHand')}")
                    print(f"    Description: {loc_detail.get('Description', 'N/A')}")
                    break
            
            if not found_location:
                print(f"  ✗ Location {location} not found in LocationDetails")
                print(f"  Available locations:")
                for loc_detail in location_details:
                    print(f"    - {loc_detail.get('Location')}: qty={loc_detail.get('QuantityAvailable')}")
        
        print("\n" + "=" * 100)
        print("NOTE: This is current data from Elasticsearch")
        print("The raw data file may have older snapshots")
        
    except Exception as e:
        print(f"Error querying Elasticsearch: {e}")
        import traceback
        traceback.print_exc()
        return 1
    
    return 0


if __name__ == "__main__":
    sys.exit(main())
