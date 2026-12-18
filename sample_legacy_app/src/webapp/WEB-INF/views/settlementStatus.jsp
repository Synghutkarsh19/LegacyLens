<%@ page contentType="text/html;charset=UTF-8" language="java" %>
<%@ taglib prefix="c" uri="http://java.sun.com/jsp/jstl/core" %>
<html>
<head><title>Legacy Settlement Status</title></head>
<body>
  <h2>Settlement Batch Monitor</h2>
  <p>Batch Ref: <c:out value="${batchRef}"/></p>
  <p>Status: <c:out value="${settlementStatus}"/></p>
</body>
</html>
