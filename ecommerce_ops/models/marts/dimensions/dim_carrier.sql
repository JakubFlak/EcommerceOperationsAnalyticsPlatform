{{ config(materialized='table') }}

with carriers as (

    select distinct
        carrier as carrier_name
    from {{ ref('stg_logistics__shipments') }}

)

select
    row_number() over (
        order by carrier_name
    ) as carrier_key,

    carrier_name

from carriers
