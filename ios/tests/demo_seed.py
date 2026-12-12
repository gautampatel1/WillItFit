import json, sys
welcomed = sys.argv[2] != "onboard"
lib = {
 "items": [
  {"id": "a1", "name": "Dresser", "w": 160, "d": 50, "h": 96, "price": 399},
  {"id": "a2", "name": "Three-seat sofa", "w": 208, "d": 89, "h": 84, "price": 899},
  {"id": "a3", "name": "Fridge", "w": 91, "d": 74, "h": 178, "price": 1299},
  {"id": "a4", "name": "TV box", "w": 160, "d": 96, "h": 25}],
 "places": [
  {"id": "p1", "name": "New apartment", "openings": [
    {"id": "o1", "name": "Front door", "width": 86.4, "height": 203.2},
    {"id": "o2", "name": "Bedroom door", "width": 72.5, "height": 203.2}]},
  {"id": "p2", "name": "Current home", "openings": []}],
 "routes": {
  "cap_20261208_011758": {"name": "Front door to bedroom", "placeId": "p1", "uploaded": False},
  "cap_20261208_123030": {"name": "Hall to Room 2", "placeId": "p1", "uploaded": False},
  "cap_20261208_124750": {"name": "Living room to Room 2", "placeId": "p1", "uploaded": False}},
 "results": {}, "welcomed": welcomed,
 "account": {"name": "Gautam", "email": "student@example.com", "joined": 0, "plan": "free", "notifyResults": True, "emailTips": False, "emailOffers": False} if welcomed else None,
 "history": []}
if lib["account"] is None: del lib["account"]
json.dump(lib, open(sys.argv[1], "w"))
