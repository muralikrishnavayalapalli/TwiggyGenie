from app.schemas import normalise_allergens

# Test with "nuts"
result = normalise_allergens(["nuts"])
print("normalise_allergens result for nuts:", result)

# Test with "tree_nut"
result = normalise_allergens(["tree_nut"])
print("normalise_allergens result for tree_nut:", result)

# Test with invalid allergen
try:
    result = normalise_allergens(["sesame"])
    print("normalise_allergens result for sesame:", result)
except ValueError as e:
    print("normalise_allergens error for sesame:", e)
