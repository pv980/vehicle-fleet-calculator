"""Total Cost of Ownership modelling for the Australian vehicle market."""

# Annual depreciation rate by vehicle age: steep for near-new cars, flattening
# out once the vehicle has bottomed out. (max_age_inclusive, rate)
DEPRECIATION_CURVE = ((3, 0.18), (6, 0.12), (10, 0.08))
DEPRECIATION_FLOOR_RATE = 0.04

BASE_ANNUAL_INSURANCE = 1100
BASE_ANNUAL_MAINTENANCE = 800
NATIONAL_ELECTRICITY_AUD_PER_KWH = 0.35

# Maintenance grows 5% per year for every year beyond this age.
MAINTENANCE_AGE_THRESHOLD = 5
MAINTENANCE_AGE_ESCALATION = 0.05


def get_australian_market_adjustments():
    """Returns common adjustments for Australian market conditions."""
    return {
        "rego_by_state": {
            "NSW": {"base": 950, "discount": 100},  # $100 discount from 2026-2027 NSW Budget
            "VIC": {"base": 850, "discount": 0},
            "QLD": {"base": 750, "discount": 0},
            "WA": {"base": 800, "discount": 0},
            "SA": {"base": 800, "discount": 0},
            "TAS": {"base": 750, "discount": 0},
            "ACT": {"base": 900, "discount": 0},
            "NT": {"base": 700, "discount": 0},
        },
        "fuel_prices": {
            "national_average": 1.95,
            "city_average": 2.05,
            "rural_average": 2.15,
        },
        "electricity_prices": {
            "national_average": NATIONAL_ELECTRICITY_AUD_PER_KWH,
        },
        "insurance_factors": {
            "young_driver": 2.0,  # Under 25
            "senior_driver": 0.8,  # Over 65
            "clean_record": 0.7,
            "claims_history": 1.5,
        },
    }


def get_depreciation_rate(vehicle_age: int) -> float:
    """Returns the annual depreciation rate for a vehicle of the given age."""
    for max_age, rate in DEPRECIATION_CURVE:
        if vehicle_age <= max_age:
            return rate
    return DEPRECIATION_FLOOR_RATE


def calculate_depreciation_schedule(purchase_price, years_owned=5, vehicle_age=5):
    """Returns a year-by-year depreciation breakdown."""
    current_value = purchase_price
    schedule = []

    for year in range(1, years_owned + 1):
        current_age = vehicle_age + year
        rate = get_depreciation_rate(current_age)

        yearly_drop = current_value * rate
        current_value -= yearly_drop

        schedule.append({
            "year": year,
            "vehicle_age": current_age,
            "depreciation_rate": round(rate * 100, 1),
            "depreciation_amount": round(yearly_drop, 2),
            "residual_value": round(current_value, 2),
        })

    return schedule


def calculate_tco(
    purchase_price,
    years_owned=5,
    fuel_efficiency=9.5,
    annual_km=15000,
    vehicle_age=5,
    state="NSW",
    fuel_price=None,
    insurance_factor=1.0,
    energy_kwh_per_100km=None,
    electricity_price=None,
):
    """
    Calculates the Total Cost of Ownership (TCO) with dynamic depreciation mapping.

    Args:
        purchase_price: Vehicle purchase price
        years_owned: Years of ownership
        fuel_efficiency: Litres per 100km (ignored when energy_kwh_per_100km is set)
        annual_km: Annual kilometres driven
        vehicle_age: Current age of vehicle in years
        state: Australian state for registration costs (NSW, VIC, QLD, etc.)
        fuel_price: Custom fuel price per litre (None uses national average)
        insurance_factor: Multiplier for insurance costs (1.0 = average)
        energy_kwh_per_100km: EV consumption; when set, energy is costed as electricity
        electricity_price: AUD per kWh (None uses the national average)
    """
    adjustments = get_australian_market_adjustments()

    rego_by_state = adjustments["rego_by_state"]
    state_data = rego_by_state.get(state, rego_by_state["NSW"])
    annual_registration_and_ctp = state_data["base"] - state_data["discount"]

    if energy_kwh_per_100km:
        if electricity_price is None:
            electricity_price = adjustments["electricity_prices"]["national_average"]
        annual_fuel_cost = (annual_km / 100) * energy_kwh_per_100km * electricity_price
    else:
        if fuel_price is None:
            fuel_price = adjustments["fuel_prices"]["national_average"]
        annual_fuel_cost = (annual_km / 100) * fuel_efficiency * fuel_price

    annual_insurance = BASE_ANNUAL_INSURANCE * insurance_factor

    age_multiplier = 1.0 + max(0, vehicle_age - MAINTENANCE_AGE_THRESHOLD) * MAINTENANCE_AGE_ESCALATION
    annual_maintenance = BASE_ANNUAL_MAINTENANCE * age_multiplier

    schedule = calculate_depreciation_schedule(purchase_price, years_owned, vehicle_age)
    total_depreciation = sum(entry["depreciation_amount"] for entry in schedule)
    residual_value = schedule[-1]["residual_value"] if schedule else purchase_price

    annual_running_cost = (
        annual_registration_and_ctp
        + annual_fuel_cost
        + annual_insurance
        + annual_maintenance
    )
    total_running_cost = annual_running_cost * years_owned
    total_cost_of_ownership = total_depreciation + total_running_cost

    lifetime_rego = round(annual_registration_and_ctp * years_owned, 2)
    lifetime_fuel = round(annual_fuel_cost * years_owned, 2)
    lifetime_insurance = round(annual_insurance * years_owned, 2)
    lifetime_maintenance = round(annual_maintenance * years_owned, 2)

    return {
        "purchase_price": round(purchase_price, 2),
        "residual_value": round(residual_value, 2),
        "total_depreciation": round(total_depreciation, 2),
        "annual_registration_and_ctp": lifetime_rego,
        "annual_fuel_cost": lifetime_fuel,
        "annual_insurance": lifetime_insurance,
        "annual_maintenance": lifetime_maintenance,
        "total_running_cost": round(total_running_cost, 2),
        "total_cost_of_ownership": round(total_cost_of_ownership, 2),
        "depreciation_schedule": schedule,
        "breakdown": {
            "Depreciation": round(total_depreciation, 2),
            "Fuel": lifetime_fuel,
            "Rego & CTP": lifetime_rego,
            "Insurance": lifetime_insurance,
            "Maintenance": lifetime_maintenance,
        },
    }
