db.runCommand({
  "collMod": "geokrety",
  "validator": {
    "$jsonSchema": {
      "bsonType": "object",
      "required": [
        "gk_id",
        "gk_code",
        "type",
        "date_created",
        "date_updated",
        "missing",
        "moves_count",
        "has_path"
      ],
      "properties": {
        "gk_id": {
          "bsonType": "int"
        },
        "gk_code": {
          "bsonType": "string",
          "pattern": "^GK[0-9A-F]+$"
        },
        "type": {
          "enum": [
            "A Pebble",
            "A Playing Card",
            "A book/CD/DVD",
            "A car",
            "A coin",
            "A dog",
            "A human",
            "Easter Egg",
            "Jigsaw part",
            "KretyPost",
            "Traditional"
          ]
        },
        "date_created": {
          "bsonType": "date"
        },
        "date_updated": {
          "bsonType": "date"
        },
        "missing": {
          "bsonType": "bool"
        },
        "moves_count": {
          "bsonType": "int",
          "minimum": 0
        },
        "has_path": {
          "bsonType": "bool"
        },
        "distance_km": {
          "bsonType": "number",
          "minimum": 0
        },
        "places_count": {
          "bsonType": "int",
          "minimum": 0
        },
        "owner_id": {
          "bsonType": "string"
        },
        "holder_id": {
          "bsonType": "string"
        },
        "quality_flags": {
          "bsonType": "array",
          "items": {
            "bsonType": "string"
          }
        }
      }
    }
  },
  "validationLevel": "strict",
  "validationAction": "error"
});
db.runCommand({
  "collMod": "gk_moves",
  "validator": {
    "$jsonSchema": {
      "bsonType": "object",
      "required": [
        "gk_id",
        "seq",
        "date"
      ],
      "properties": {
        "gk_id": {
          "bsonType": "int"
        },
        "seq": {
          "bsonType": "int",
          "minimum": 0
        },
        "date": {
          "bsonType": "date"
        },
        "move_id": {
          "bsonType": "int"
        },
        "user_id": {
          "bsonType": "string"
        },
        "type": {
          "enum": [
            "archive",
            "comment",
            "dip",
            "drop",
            "grab",
            "met"
          ]
        },
        "location_origin": {
          "enum": [
            "path",
            "current_position",
            "previous_event"
          ]
        },
        "location": {
          "bsonType": "object",
          "required": [
            "type",
            "coordinates"
          ],
          "properties": {
            "type": {
              "enum": [
                "Point"
              ]
            },
            "coordinates": {
              "bsonType": "array",
              "minItems": 2,
              "maxItems": 2,
              "items": {
                "bsonType": [
                  "int",
                  "long",
                  "double",
                  "decimal"
                ]
              }
            }
          }
        },
        "quality_flags": {
          "bsonType": "array",
          "items": {
            "bsonType": "string"
          }
        }
      }
    }
  },
  "validationLevel": "strict",
  "validationAction": "error"
});
db.runCommand({
  "collMod": "gk_users",
  "validator": {
    "$jsonSchema": {
      "bsonType": "object",
      "required": [
        "user_id",
        "geokrety_owned",
        "geokrety_held",
        "moves_total"
      ],
      "properties": {
        "user_id": {
          "bsonType": "string"
        },
        "geokrety_owned": {
          "bsonType": "int",
          "minimum": 0
        },
        "geokrety_held": {
          "bsonType": "int",
          "minimum": 0
        },
        "moves_total": {
          "bsonType": "int",
          "minimum": 0
        },
        "first_move": {
          "bsonType": "date"
        },
        "last_move": {
          "bsonType": "date"
        }
      }
    }
  },
  "validationLevel": "strict",
  "validationAction": "error"
});
db.runCommand({
  "collMod": "osm_links",
  "validator": {
    "$jsonSchema": {
      "bsonType": "object",
      "required": [
        "waypoint",
        "country",
        "category",
        "osm_ref",
        "distance_m",
        "location",
        "tags"
      ],
      "properties": {
        "waypoint": {
          "bsonType": "string"
        },
        "country": {
          "bsonType": "string"
        },
        "category": {
          "enum": [
            "forest",
            "park",
            "trail",
            "attraction"
          ]
        },
        "osm_ref": {
          "bsonType": "string"
        },
        "osm_type": {
          "bsonType": "string"
        },
        "osm_id": {
          "bsonType": [
            "int",
            "long"
          ]
        },
        "distance_m": {
          "bsonType": "number",
          "minimum": 0,
          "maximum": 500
        },
        "location": {
          "bsonType": "object",
          "required": [
            "type",
            "coordinates"
          ],
          "properties": {
            "type": {
              "enum": [
                "Point"
              ]
            },
            "coordinates": {
              "bsonType": "array",
              "minItems": 2,
              "maxItems": 2,
              "items": {
                "bsonType": [
                  "int",
                  "long",
                  "double",
                  "decimal"
                ]
              }
            }
          }
        },
        "tags": {
          "bsonType": "object"
        },
        "cache_code": {
          "bsonType": "string"
        },
        "cache_link": {
          "enum": [
            "code",
            "proximity"
          ]
        },
        "cache_distance_m": {
          "bsonType": "number",
          "minimum": 0
        },
        "waypoint_geokrety_count": {
          "bsonType": "int",
          "minimum": 0
        },
        "waypoint_coordinates_count": {
          "bsonType": "int",
          "minimum": 0
        },
        "waypoint_max_deviation_m": {
          "bsonType": "number",
          "minimum": 0
        },
        "quality_flags": {
          "bsonType": "array",
          "items": {
            "bsonType": "string"
          }
        }
      }
    }
  },
  "validationLevel": "strict",
  "validationAction": "error"
});
