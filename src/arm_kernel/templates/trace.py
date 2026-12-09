TRACE_VIEW = """
<h4>Trace:</h4>
<table style='font-family:"Courier New", Courier, monospace;'>
<tr>
    <th>Step</th>
    <th>Address</th>
    <th>Instruction</th>
    <th style="text-align: left">Changed</th>
</tr>
{% for step in steps %}
<tr>
    <td>{{step[0]}}</td>
    <td>{{step[1]}}</td>
    <td style="text-align: left">{{step[2]}}</td>
    <td style="text-align: left">{{step[3]}}</td>
</tr>
{% endfor %}
</table>
{% if truncated %}<p>Only the first {{limit}} instructions are shown.</p>{% endif %}
"""
