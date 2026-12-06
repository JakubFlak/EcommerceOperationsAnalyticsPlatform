with payment_summary as (

    select
        order_id,

        count(*) as payment_attempt_count,

        count(*) filter (
            where payment_status = 'succeeded'
        ) as successful_payment_count,

        sum(amount_gross) filter (
            where payment_status = 'succeeded'
        ) as successful_payment_amount

    from {{ ref('stg_payments__payments') }}
    group by order_id

),

refund_summary as (

    select
        p.order_id,

        sum(r.amount_gross) as successful_refund_amount

    from {{ ref('stg_payments__refunds') }} r
    inner join {{ ref('stg_payments__payments') }} p
        on r.payment_id = p.payment_id

    where r.refund_status = 'succeeded'

    group by p.order_id

)

select
    p.order_id,
    p.payment_attempt_count,
    p.successful_payment_count,
    coalesce(p.successful_payment_amount, 0) as successful_payment_amount,
    coalesce(r.successful_refund_amount, 0) as successful_refund_amount,

    coalesce(p.successful_payment_amount, 0)
        - coalesce(r.successful_refund_amount, 0) as net_paid_amount,

    p.successful_payment_count > 0 as has_successful_payment

from payment_summary p
left join refund_summary r
    on p.order_id = r.order_id
